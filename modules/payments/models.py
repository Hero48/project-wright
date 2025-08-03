from datetime import datetime
from database import db
import json

class Transaction(db.Model):
    __tablename__ = 'transactions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    # Transaction Details
    transaction_id = db.Column(db.String(100), unique=True, nullable=False, index=True)  # Our internal ID
    paystack_reference = db.Column(db.String(100), unique=True, nullable=False, index=True)  # Paystack reference
    paystack_access_code = db.Column(db.String(100), nullable=True)  # Paystack access code

    # Payment Information
    amount = db.Column(db.Integer, nullable=False)  # Amount in kobo (Paystack uses kobo)
    currency = db.Column(db.String(3), default='GHS', nullable=False)  # GHS for Ghana Cedis
    credits_purchased = db.Column(db.Integer, nullable=False)  # Number of credits purchased

    # Transaction Status
    status = db.Column(db.String(20), default='pending', nullable=False)
    # pending, processing, success, failed, cancelled, abandoned

    # Payment Method
    payment_method = db.Column(db.String(50), nullable=True)  # card, mobile_money, bank_transfer
    payment_channel = db.Column(db.String(50), nullable=True)  # visa, mastercard, mtn, vodafone, etc.

    # Customer Information
    customer_email = db.Column(db.String(120), nullable=False)
    customer_name = db.Column(db.String(200), nullable=True)
    customer_phone = db.Column(db.String(20), nullable=True)

    # Paystack Response Data
    paystack_response = db.Column(db.Text, nullable=True)  # JSON string of Paystack response
    gateway_response = db.Column(db.String(200), nullable=True)  # Gateway response message

    # Transaction Metadata
    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.Text, nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    paid_at = db.Column(db.DateTime, nullable=True)
    failed_at = db.Column(db.DateTime, nullable=True)

    def set_paystack_response(self, response_data):
        """Store Paystack response as JSON"""
        self.paystack_response = json.dumps(response_data)

    def get_paystack_response(self):
        """Retrieve Paystack response from JSON"""
        try:
            return json.loads(self.paystack_response) if self.paystack_response else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    def get_amount_in_cedis(self):
        """Convert amount from kobo to cedis"""
        return self.amount / 100

    def mark_as_successful(self, paystack_data=None):
        """Mark transaction as successful"""
        self.status = 'success'
        self.paid_at = datetime.utcnow()
        if paystack_data:
            self.set_paystack_response(paystack_data)
            # Extract additional info from Paystack response
            if 'authorization' in paystack_data:
                auth = paystack_data['authorization']
                self.payment_method = auth.get('channel', self.payment_method)
                self.payment_channel = auth.get('card_type', self.payment_channel)
            self.gateway_response = paystack_data.get('gateway_response', self.gateway_response)

    def mark_as_failed(self, reason=None, paystack_data=None):
        """Mark transaction as failed"""
        self.status = 'failed'
        self.failed_at = datetime.utcnow()
        if reason:
            self.gateway_response = reason
        if paystack_data:
            self.set_paystack_response(paystack_data)

    def is_successful(self):
        """Check if transaction was successful"""
        return self.status == 'success'

    def is_pending(self):
        """Check if transaction is still pending"""
        return self.status in ['pending', 'processing']

    def to_dict(self):
        """Convert transaction to dictionary"""
        return {
            'id': self.id,
            'transaction_id': self.transaction_id,
            'paystack_reference': self.paystack_reference,
            'amount': self.get_amount_in_cedis(),
            'currency': self.currency,
            'credits_purchased': self.credits_purchased,
            'status': self.status,
            'payment_method': self.payment_method,
            'payment_channel': self.payment_channel,
            'gateway_response': self.gateway_response,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'paid_at': self.paid_at.isoformat() if self.paid_at else None
        }

    def __repr__(self):
        return f'<Transaction {self.transaction_id}: {self.get_amount_in_cedis()} {self.currency}>'


class PaymentPlan(db.Model):
    __tablename__ = 'payment_plans'

    id = db.Column(db.Integer, primary_key=True)

    # Plan Details
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    credits = db.Column(db.Integer, nullable=False)  # Number of credits
    price = db.Column(db.Integer, nullable=False)  # Price in kobo
    currency = db.Column(db.String(3), default='GHS', nullable=False)

    # Plan Features
    is_popular = db.Column(db.Boolean, default=False, nullable=False)
    bonus_credits = db.Column(db.Integer, default=0, nullable=False)  # Bonus credits for this plan
    discount_percentage = db.Column(db.Integer, default=0, nullable=False)  # Discount percentage

    # Plan Status
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def get_price_in_cedis(self):
        """Convert price from kobo to cedis"""
        return self.price / 100

    def get_total_credits(self):
        """Get total credits including bonus"""
        return self.credits + self.bonus_credits

    def get_price_per_credit(self):
        """Calculate price per credit in cedis"""
        total_credits = self.get_total_credits()
        if total_credits > 0:
            return self.get_price_in_cedis() / total_credits
        return 0

    def get_savings_amount(self, individual_price=200):
        """Calculate savings compared to buying individual tokens"""
        total_individual_cost = self.credits * individual_price
        plan_price = self.get_price_in_cedis()
        savings = total_individual_cost - plan_price
        return max(0, savings)  # Return 0 if no savings

    def get_savings_percentage(self, individual_price=200):
        """Calculate savings percentage compared to individual pricing"""
        total_individual_cost = self.credits * individual_price
        savings = self.get_savings_amount(individual_price)
        if total_individual_cost > 0:
            return round((savings / total_individual_cost) * 100, 0)
        return 0

    def to_dict(self):
        """Convert payment plan to dictionary"""
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'credits': self.credits,
            'bonus_credits': self.bonus_credits,
            'total_credits': self.get_total_credits(),
            'price': self.get_price_in_cedis(),
            'currency': self.currency,
            'price_per_credit': round(self.get_price_per_credit(), 2),
            'discount_percentage': self.discount_percentage,
            'is_popular': self.is_popular,
            'is_active': self.is_active
        }

    @staticmethod
    def get_active_plans():
        """Get all active payment plans ordered by sort_order"""
        return PaymentPlan.query.filter_by(is_active=True).order_by(PaymentPlan.sort_order).all()

    def __repr__(self):
        return f'<PaymentPlan {self.name}: {self.credits} credits for {self.get_price_in_cedis()} {self.currency}>'


class PaymentWebhook(db.Model):
    __tablename__ = 'payment_webhooks'

    id = db.Column(db.Integer, primary_key=True)

    # Webhook Details
    event_type = db.Column(db.String(50), nullable=False)  # charge.success, charge.failed, etc.
    paystack_reference = db.Column(db.String(100), nullable=False, index=True)

    # Webhook Data
    webhook_data = db.Column(db.Text, nullable=False)  # Full webhook payload
    processed = db.Column(db.Boolean, default=False, nullable=False)
    processing_notes = db.Column(db.Text, nullable=True)

    # Request Information
    ip_address = db.Column(db.String(45), nullable=True)
    user_agent = db.Column(db.Text, nullable=True)
    headers = db.Column(db.Text, nullable=True)  # Request headers as JSON

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    processed_at = db.Column(db.DateTime, nullable=True)

    def set_webhook_data(self, data):
        """Store webhook data as JSON"""
        self.webhook_data = json.dumps(data)

    def get_webhook_data(self):
        """Retrieve webhook data from JSON"""
        try:
            return json.loads(self.webhook_data)
        except (json.JSONDecodeError, TypeError):
            return {}

    def set_headers(self, headers_dict):
        """Store request headers as JSON"""
        self.headers = json.dumps(dict(headers_dict))

    def get_headers(self):
        """Retrieve request headers from JSON"""
        try:
            return json.loads(self.headers) if self.headers else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    def mark_as_processed(self, notes=None):
        """Mark webhook as processed"""
        self.processed = True
        self.processed_at = datetime.utcnow()
        if notes:
            self.processing_notes = notes

    def __repr__(self):
        return f'<PaymentWebhook {self.id}: {self.event_type} - {self.paystack_reference}>'


class RefundRequest(db.Model):
    __tablename__ = 'refund_requests'

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transactions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    # Refund Details
    reason = db.Column(db.Text, nullable=False)
    amount = db.Column(db.Integer, nullable=False)  # Amount to refund in kobo
    credits_to_deduct = db.Column(db.Integer, nullable=False)  # Credits to remove from user account

    # Status
    status = db.Column(db.String(20), default='pending', nullable=False)
    # pending, approved, rejected, processed, failed

    # Admin Notes
    admin_notes = db.Column(db.Text, nullable=True)
    processed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # Paystack Refund Data
    paystack_refund_id = db.Column(db.String(100), nullable=True)
    paystack_response = db.Column(db.Text, nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    processed_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    transaction = db.relationship('Transaction', backref='refund_requests', lazy=True)
    requester = db.relationship('User', foreign_keys=[user_id], backref='refund_requests', lazy=True)
    processor = db.relationship('User', foreign_keys=[processed_by], backref='processed_refunds', lazy=True)

    def get_amount_in_cedis(self):
        """Convert refund amount from kobo to cedis"""
        return self.amount / 100

    def approve_refund(self, admin_user_id, notes=None):
        """Approve the refund request"""
        self.status = 'approved'
        self.processed_by = admin_user_id
        self.processed_at = datetime.utcnow()
        if notes:
            self.admin_notes = notes

    def reject_refund(self, admin_user_id, notes=None):
        """Reject the refund request"""
        self.status = 'rejected'
        self.processed_by = admin_user_id
        self.processed_at = datetime.utcnow()
        if notes:
            self.admin_notes = notes

    def __repr__(self):
        return f'<RefundRequest {self.id}: {self.get_amount_in_cedis()} {self.status}>'
