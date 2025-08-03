from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate

# Initialize extensions
db = SQLAlchemy()
migrate = Migrate()

def init_db(app):
    """Initialize database with Flask app"""
    db.init_app(app)
    migrate.init_app(app, db)

    # Import all models here to ensure they are registered
    from modules.auth.models import User
    from modules.projects.models import Project, ProjectHistory, UserCredits
    from modules.payments.models import Transaction

    with app.app_context():
        try:
            # Create all tables if they don't exist
            db.create_all()

            # Only create admin user if no users exist (fresh database)
            existing_users = User.query.count()
            if existing_users == 0:
                print("Creating default admin user...")
                from werkzeug.security import generate_password_hash
                admin = User(
                    username='admin',
                    email='admin@projectwright.com',
                    password_hash=generate_password_hash('admin123'),
                    is_admin=True,
                    is_active=True,
                    email_verified=True
                )
                db.session.add(admin)
                db.session.commit()  # Commit admin user first to get the ID

                # Create initial credits for admin
                admin_credits = UserCredits(user_id=admin.id, credits=100)
                db.session.add(admin_credits)
                db.session.commit()
                print(f"Admin user created with ID: {admin.id}")
            else:
                print(f"Database already contains {existing_users} users, skipping admin creation")

        except Exception as e:
            print(f"Database initialization error: {e}")
            # Don't raise the error, let the app continue
            pass
