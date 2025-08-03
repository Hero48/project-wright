from flask import render_template, redirect, url_for, flash, request, current_app, jsonify
from flask_login import login_required, current_user
from . import payments_bp
from .models import Transaction, PaymentPlan, PaymentWebhook
from modules.projects.models import UserCredits
from modules.auth.models import User
from database import db
from datetime import datetime
import json
import requests
import hashlib
import hmac
import uuid

@payments_bp.route('/buy-credits')
@login_required
def buy_credits():
    """Show available credit packages"""
    plans = PaymentPlan.get_active_plans()

    # Create default plans if none exist
    if not plans:
        create_default_plans()
        plans = PaymentPlan.get_active_plans()

    user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
    current_credits = user_credits.credits if user_credits else 0

    return render_template('payments/buy_credits.html',
                         plans=plans,
                         current_credits=current_credits)

@payments_bp.route('/initialize', methods=['POST'])
@login_required
def initialize_payment():
    """Initialize Paystack payment"""
    try:
        data = request.get_json() if request.is_json else request.form

        plan_id = data.get('plan_id')
        if not plan_id:
            return jsonify({'success': False, 'message': 'Plan ID is required'}), 400

        plan = PaymentPlan.query.get(plan_id)
        if not plan or not plan.is_active:
            return jsonify({'success': False, 'message': 'Invalid payment plan'}), 400

        # Generate transaction reference
        reference = f"txn_{uuid.uuid4().hex[:16]}"

        # Create transaction record
        transaction = Transaction(
            user_id=current_user.id,
            transaction_id=reference,
            paystack_reference=reference,
            amount=plan.price,
            currency=plan.currency,
            credits_purchased=plan.get_total_credits(),
            customer_email=current_user.email,
            customer_name=current_user.get_full_name(),
            status='pending',
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string
        )

        db.session.add(transaction)
        db.session.commit()

        # Initialize Paystack payment
        paystack_data = {
            'email': current_user.email,
            'amount': plan.price,  # Amount in kobo
            'currency': plan.currency,
            'reference': reference,
            'callback_url': url_for('payments.verify_payment', _external=True),
            'metadata': {
                'user_id': current_user.id,
                'plan_id': plan.id,
                'credits': plan.get_total_credits()
            }
        }

        headers = {
            'Authorization': f'Bearer {current_app.config["PAYSTACK_SECRET_KEY"]}',
            'Content-Type': 'application/json'
        }

        response = requests.post(
            'https://api.paystack.co/transaction/initialize',
            json=paystack_data,
            headers=headers
        )

        if response.status_code == 200:
            result = response.json()
            if result['status']:
                transaction.paystack_access_code = result['data']['access_code']
                db.session.commit()

                return jsonify({
                    'success': True,
                    'authorization_url': result['data']['authorization_url'],
                    'access_code': result['data']['access_code'],
                    'reference': reference
                })
            else:
                transaction.status = 'failed'
                transaction.gateway_response = result.get('message', 'Payment initialization failed')
                db.session.commit()

                return jsonify({
                    'success': False,
                    'message': result.get('message', 'Payment initialization failed')
                }), 400
        else:
            transaction.status = 'failed'
            transaction.gateway_response = f'HTTP {response.status_code}'
            db.session.commit()

            return jsonify({
                'success': False,
                'message': 'Payment service unavailable'
            }), 500

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Payment initialization error: {str(e)}')
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@payments_bp.route('/verify')
@login_required
def verify_payment():
    """Verify payment and add credits"""
    reference = request.args.get('reference')

    if not reference:
        flash('Invalid payment reference', 'error')
        return redirect(url_for('payments.buy_credits'))

    transaction = Transaction.query.filter_by(
        paystack_reference=reference,
        user_id=current_user.id
    ).first()

    if not transaction:
        flash('Transaction not found', 'error')
        return redirect(url_for('payments.buy_credits'))

    if transaction.is_successful():
        flash('Payment already verified and credits added!', 'success')
        return redirect(url_for('dashboard'))

    try:
        # Verify with Paystack
        headers = {
            'Authorization': f'Bearer {current_app.config["PAYSTACK_SECRET_KEY"]}'
        }

        response = requests.get(
            f'https://api.paystack.co/transaction/verify/{reference}',
            headers=headers
        )

        if response.status_code == 200:
            result = response.json()

            if result['status'] and result['data']['status'] == 'success':
                # Payment successful
                paystack_data = result['data']
                transaction.mark_as_successful(paystack_data)

                # Add credits to user account
                user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
                if not user_credits:
                    user_credits = UserCredits(user_id=current_user.id, credits=0)
                    db.session.add(user_credits)

                user_credits.add_credits(transaction.credits_purchased, from_purchase=True)
                db.session.commit()

                flash(f'Payment successful! {transaction.credits_purchased} credits added to your account.', 'success')
                return redirect(url_for('dashboard'))
            else:
                # Payment failed
                transaction.mark_as_failed(result['data'].get('gateway_response', 'Payment failed'))
                db.session.commit()

                flash('Payment verification failed. Please contact support if amount was deducted.', 'error')
                return redirect(url_for('payments.buy_credits'))
        else:
            flash('Payment verification service unavailable. Please contact support.', 'error')
            return redirect(url_for('payments.buy_credits'))

    except Exception as e:
        current_app.logger.error(f'Payment verification error: {str(e)}')
        flash('Error verifying payment. Please contact support.', 'error')
        return redirect(url_for('payments.buy_credits'))

@payments_bp.route('/webhook', methods=['POST'])
def webhook():
    """Handle Paystack webhooks"""
    try:
        # Verify webhook signature
        signature = request.headers.get('x-paystack-signature')
        if not signature:
            return 'No signature', 400

        payload = request.get_data()
        expected_signature = hmac.new(
            current_app.config['PAYSTACK_SECRET_KEY'].encode('utf-8'),
            payload,
            hashlib.sha512
        ).hexdigest()

        if signature != expected_signature:
            current_app.logger.warning('Invalid webhook signature')
            return 'Invalid signature', 400

        # Parse webhook data
        data = request.get_json()
        event_type = data.get('event')
        event_data = data.get('data', {})

        # Store webhook for processing
        webhook_record = PaymentWebhook(
            event_type=event_type,
            paystack_reference=event_data.get('reference', ''),
            ip_address=request.remote_addr,
            user_agent=request.user_agent.string
        )

        webhook_record.set_webhook_data(data)
        webhook_record.set_headers(request.headers)

        db.session.add(webhook_record)
        db.session.commit()

        # Process webhook
        if event_type == 'charge.success':
            process_successful_payment(event_data, webhook_record.id)
        elif event_type == 'charge.failed':
            process_failed_payment(event_data, webhook_record.id)

        webhook_record.mark_as_processed('Webhook processed successfully')
        db.session.commit()

        return 'OK', 200

    except Exception as e:
        current_app.logger.error(f'Webhook processing error: {str(e)}')
        return 'Error processing webhook', 500

@payments_bp.route('/history')
@login_required
def history():
    """View payment history"""
    page = request.args.get('page', 1, type=int)
    transactions = Transaction.query.filter_by(user_id=current_user.id)\
                                  .order_by(Transaction.created_at.desc())\
                                  .paginate(page=page, per_page=10, error_out=False)

    return render_template('payments/history.html', transactions=transactions)

@payments_bp.route('/transaction/<int:transaction_id>')
@login_required
def transaction_details(transaction_id):
    """View transaction details"""
    transaction = Transaction.query.filter_by(
        id=transaction_id,
        user_id=current_user.id
    ).first_or_404()

    return render_template('payments/transaction_details.html', transaction=transaction)

# API Routes
@payments_bp.route('/api/verify', methods=['POST'])
@login_required
def api_verify_payment():
    """API endpoint for payment verification"""
    try:
        data = request.get_json()
        reference = data.get('reference')

        if not reference:
            return jsonify({'success': False, 'message': 'Reference required'}), 400

        transaction = Transaction.query.filter_by(
            paystack_reference=reference,
            user_id=current_user.id
        ).first()

        if not transaction:
            return jsonify({'success': False, 'message': 'Transaction not found'}), 404

        if transaction.is_successful():
            return jsonify({
                'success': True,
                'message': 'Payment already verified',
                'credits_added': transaction.credits_purchased
            })

        # Verify with Paystack
        headers = {
            'Authorization': f'Bearer {current_app.config["PAYSTACK_SECRET_KEY"]}'
        }

        response = requests.get(
            f'https://api.paystack.co/transaction/verify/{reference}',
            headers=headers
        )

        if response.status_code == 200:
            result = response.json()

            if result['status'] and result['data']['status'] == 'success':
                # Mark transaction as successful
                transaction.mark_as_successful(result['data'])

                # Add credits
                user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
                if not user_credits:
                    user_credits = UserCredits(user_id=current_user.id, credits=0)
                    db.session.add(user_credits)

                user_credits.add_credits(transaction.credits_purchased, from_purchase=True)
                db.session.commit()

                return jsonify({
                    'success': True,
                    'message': 'Payment verified successfully',
                    'credits_added': transaction.credits_purchased
                })
            else:
                transaction.mark_as_failed(result['data'].get('gateway_response'))
                db.session.commit()

                return jsonify({
                    'success': False,
                    'message': 'Payment verification failed'
                }), 400
        else:
            return jsonify({
                'success': False,
                'message': 'Verification service unavailable'
            }), 500

    except Exception as e:
        current_app.logger.error(f'API payment verification error: {str(e)}')
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

def process_successful_payment(event_data, webhook_id):
    """Process successful payment webhook"""
    try:
        reference = event_data.get('reference')
        transaction = Transaction.query.filter_by(paystack_reference=reference).first()

        if transaction and not transaction.is_successful():
            transaction.mark_as_successful(event_data)

            # Add credits if not already added
            user_credits = UserCredits.query.filter_by(user_id=transaction.user_id).first()
            if not user_credits:
                user_credits = UserCredits(user_id=transaction.user_id, credits=0)
                db.session.add(user_credits)

            user_credits.add_credits(transaction.credits_purchased, from_purchase=True)
            db.session.commit()

    except Exception as e:
        current_app.logger.error(f'Error processing successful payment webhook: {str(e)}')

def process_failed_payment(event_data, webhook_id):
    """Process failed payment webhook"""
    try:
        reference = event_data.get('reference')
        transaction = Transaction.query.filter_by(paystack_reference=reference).first()

        if transaction and transaction.is_pending():
            transaction.mark_as_failed(event_data.get('gateway_response', 'Payment failed'))
            db.session.commit()

    except Exception as e:
        current_app.logger.error(f'Error processing failed payment webhook: {str(e)}')

def create_default_plans():
    """Create default payment plans"""
    try:
        default_plans = [
            {
                'name': 'Standard',
                'description': 'Perfect for a single project',
                'credits': 1,
                'price': 20000,  # ₵200.00 in kobo
                'bonus_credits': 0,
                'discount_percentage': 0,
                'is_popular': False,
                'sort_order': 1
            },
            {
                'name': 'Premium',
                'description': 'Best value for multiple projects - Save ₵100.00!',
                'credits': 3,
                'price': 50000,  # ₵500.00 in kobo (saves ₵100 vs individual)
                'bonus_credits': 0,
                'discount_percentage': 17,
                'is_popular': True,
                'sort_order': 2
            },
            {
                'name': 'Professional',
                'description': 'Maximum savings for serious students - Save ₵300.00!',
                'credits': 6,
                'price': 90000,  # ₵900.00 in kobo (saves ₵300 vs individual)
                'bonus_credits': 0,
                'discount_percentage': 25,
                'is_popular': False,
                'sort_order': 3
            }
        ]

        for plan_data in default_plans:
            plan = PaymentPlan(**plan_data)
            db.session.add(plan)

        db.session.commit()
        current_app.logger.info('Default payment plans created')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error creating default plans: {str(e)}')
