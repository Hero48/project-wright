from flask import render_template, redirect, url_for, flash, request, current_app
from flask_login import login_user, logout_user, login_required, current_user
from . import auth_bp
from .models import User
from .forms import LoginForm, SignupForm
from database import db
from datetime import datetime

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()

        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash('Your account has been deactivated. Please contact support.', 'error')
                return render_template('auth/login.html', form=form)

            login_user(user, remember=form.remember_me.data)
            user.update_last_login()

            flash(f'Welcome back, {user.get_full_name()}!', 'success')

            # Redirect to the page the user was trying to access
            next_page = request.args.get('next')
            if next_page:
                return redirect(next_page)
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password. Please try again.', 'error')

    return render_template('auth/login.html', form=form)

@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    form = SignupForm()
    if form.validate_on_submit():
        # Check if user already exists
        existing_user = User.query.filter(
            (User.email == form.email.data) | (User.username == form.username.data)
        ).first()

        if existing_user:
            if existing_user.email == form.email.data:
                flash('Email address is already registered. Please use a different email or try logging in.', 'error')
            else:
                flash('Username is already taken. Please choose a different username.', 'error')
            return render_template('auth/signup.html', form=form)

        # Create new user
        try:
            new_user = User(
                username=form.username.data,
                email=form.email.data,
                password=form.password.data,
                first_name=form.first_name.data,
                last_name=form.last_name.data
            )

            db.session.add(new_user)
            db.session.flush()  # To get the user ID

            # Create initial credits record (0 credits to start)
            from modules.projects.models import UserCredits
            user_credits = UserCredits(user_id=new_user.id, credits=0)
            db.session.add(user_credits)

            db.session.commit()

            flash('Account created successfully! You can now log in.', 'success')
            return redirect(url_for('auth.login'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error creating user account: {str(e)}')
            flash('An error occurred while creating your account. Please try again.', 'error')

    return render_template('auth/signup.html', form=form)

@auth_bp.route('/logout')
@login_required
def logout():
    username = current_user.username
    logout_user()
    flash(f'You have been logged out successfully, {username}!', 'info')
    return redirect(url_for('index'))

@auth_bp.route('/profile')
@login_required
def profile():
    """User profile page"""
    user_projects_count = len(current_user.projects)
    credits_balance = current_user.get_credits_balance()

    return render_template('auth/profile.html',
                         user=current_user,
                         projects_count=user_projects_count,
                         credits_balance=credits_balance)

@auth_bp.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    """Edit user profile"""
    from .forms import EditProfileForm
    form = EditProfileForm(obj=current_user)

    if form.validate_on_submit():
        # Check if username or email is being changed and already exists
        if form.username.data != current_user.username:
            existing_user = User.query.filter_by(username=form.username.data).first()
            if existing_user:
                flash('Username is already taken. Please choose a different username.', 'error')
                return render_template('auth/edit_profile.html', form=form)

        if form.email.data != current_user.email:
            existing_user = User.query.filter_by(email=form.email.data).first()
            if existing_user:
                flash('Email address is already registered. Please use a different email.', 'error')
                return render_template('auth/edit_profile.html', form=form)

        try:
            current_user.username = form.username.data
            current_user.email = form.email.data
            current_user.first_name = form.first_name.data
            current_user.last_name = form.last_name.data

            db.session.commit()
            flash('Profile updated successfully!', 'success')
            return redirect(url_for('auth.profile'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error updating user profile: {str(e)}')
            flash('An error occurred while updating your profile. Please try again.', 'error')

    return render_template('auth/edit_profile.html', form=form)

@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Change user password"""
    from .forms import ChangePasswordForm
    form = ChangePasswordForm()

    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash('Current password is incorrect.', 'error')
            return render_template('auth/change_password.html', form=form)

        try:
            current_user.set_password(form.new_password.data)
            db.session.commit()
            flash('Password changed successfully!', 'success')
            return redirect(url_for('auth.profile'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error changing user password: {str(e)}')
            flash('An error occurred while changing your password. Please try again.', 'error')

    return render_template('auth/change_password.html', form=form)

@auth_bp.route('/delete-account', methods=['POST'])
@login_required
def delete_account():
    """Delete user account (soft delete by deactivating)"""
    try:
        current_user.is_active = False
        db.session.commit()

        logout_user()
        flash('Your account has been deactivated. If you change your mind, please contact support.', 'info')
        return redirect(url_for('index'))

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error deactivating user account: {str(e)}')
        flash('An error occurred while deactivating your account. Please try again.', 'error')
        return redirect(url_for('auth.profile'))
