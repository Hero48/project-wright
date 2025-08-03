from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from database import db

class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)
    first_name = db.Column(db.String(50), nullable=True)
    last_name = db.Column(db.String(50), nullable=True)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    email_verified = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_login = db.Column(db.DateTime, nullable=True)

    # Relationships
    projects = db.relationship('Project', backref='user', lazy=True, cascade='all, delete-orphan')
    credits = db.relationship('UserCredits', backref='user', lazy=True, uselist=False, cascade='all, delete-orphan')
    transactions = db.relationship('Transaction', backref='user', lazy=True, cascade='all, delete-orphan')

    def __init__(self, username, email, password=None, password_hash=None, **kwargs):
        self.username = username
        self.email = email
        if password:
            self.set_password(password)
        elif password_hash:
            self.password_hash = password_hash
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)

    def set_password(self, password):
        """Hash and set the user's password"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Check if the provided password matches the user's password"""
        return check_password_hash(self.password_hash, password)

    def get_full_name(self):
        """Return user's full name"""
        if self.first_name and self.last_name:
            return f"{self.first_name} {self.last_name}"
        return self.username

    def get_credits_balance(self):
        """Get user's current credits balance"""
        from modules.projects.models import UserCredits
        user_credits = UserCredits.query.filter_by(user_id=self.id).first()
        return user_credits.credits if user_credits else 0

    def add_credits(self, amount, from_purchase=False):
        """Add credits to user's account"""
        from modules.projects.models import UserCredits
        user_credits = UserCredits.query.filter_by(user_id=self.id).first()
        if not user_credits:
            user_credits = UserCredits(user_id=self.id, credits=0)
            db.session.add(user_credits)

        user_credits.credits += amount
        if from_purchase:
            user_credits.total_purchased += amount
        user_credits.updated_at = datetime.utcnow()
        db.session.commit()
        return user_credits.credits

    def deduct_credits(self, amount):
        """Deduct credits from user's account"""
        from modules.projects.models import UserCredits
        user_credits = UserCredits.query.filter_by(user_id=self.id).first()
        if not user_credits or user_credits.credits < amount:
            return False

        user_credits.credits -= amount
        user_credits.total_used += amount
        user_credits.updated_at = datetime.utcnow()
        db.session.commit()
        return True

    def has_sufficient_credits(self, amount=1):
        """Check if user has sufficient credits"""
        return self.get_credits_balance() >= amount

    def get_total_credits_used(self):
        """Get user's total credits used"""
        from modules.projects.models import UserCredits
        user_credits = UserCredits.query.filter_by(user_id=self.id).first()
        return user_credits.total_used if user_credits else 0

    def get_total_credits_purchased(self):
        """Get user's total credits purchased"""
        from modules.projects.models import UserCredits
        user_credits = UserCredits.query.filter_by(user_id=self.id).first()
        return user_credits.total_purchased if user_credits else 0

    def update_last_login(self):
        """Update the user's last login timestamp"""
        self.last_login = datetime.utcnow()
        db.session.commit()

    def to_dict(self):
        """Convert user object to dictionary"""
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'first_name': self.first_name,
            'last_name': self.last_name,
            'full_name': self.get_full_name(),
            'is_admin': self.is_admin,
            'is_active': self.is_active,
            'email_verified': self.email_verified,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_login': self.last_login.isoformat() if self.last_login else None,
            'credits_balance': self.get_credits_balance()
        }

    def __repr__(self):
        return f'<User {self.username}>'

    # Flask-Login required methods
    def get_id(self):
        return str(self.id)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False
