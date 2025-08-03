from datetime import datetime
from database import db
import json

class Project(db.Model):
    __tablename__ = 'projects'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    # Project Information
    topic = db.Column(db.Text, nullable=False)
    school = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(100), nullable=False)
    student_name = db.Column(db.String(100), nullable=False)
    supervisor_name = db.Column(db.String(100), nullable=False)
    degree_type = db.Column(db.String(100), nullable=False)
    research_type = db.Column(db.String(50), nullable=False)
    additional_instructions = db.Column(db.Text, nullable=True)

    # Project Status
    status = db.Column(db.String(20), default='draft', nullable=False)  # draft, completed, correcting
    progress = db.Column(db.Integer, default=0, nullable=False)  # 0-100

    # Generation Settings
    university_guideline = db.Column(db.String(50), default='AAMUSTED', nullable=False)
    total_chapters = db.Column(db.Integer, default=8, nullable=False)  # Including abstract, references, appendices

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    chapters = db.relationship('ProjectChapter', backref='project', lazy=True, cascade='all, delete-orphan')
    history = db.relationship('ProjectHistory', backref='project', lazy=True, cascade='all, delete-orphan')
    corrections = db.relationship('ProjectCorrection', backref='project', lazy=True, cascade='all, delete-orphan')

    def get_completion_percentage(self):
        """Calculate project completion percentage"""
        if not self.chapters:
            return 0
        completed_chapters = sum(1 for chapter in self.chapters if chapter.status == 'completed')
        return int((completed_chapters / self.total_chapters) * 100)

    def get_generated_chapters(self):
        """Get all generated chapters in order"""
        return ProjectChapter.query.filter_by(project_id=self.id).order_by(ProjectChapter.chapter_order).all()

    def is_completed(self):
        """Check if project generation is completed"""
        return self.status == 'completed' and self.get_completion_percentage() == 100

    def to_dict(self):
        """Convert project to dictionary"""
        return {
            'id': self.id,
            'topic': self.topic,
            'school': self.school,
            'subject': self.subject,
            'student_name': self.student_name,
            'supervisor_name': self.supervisor_name,
            'degree_type': self.degree_type,
            'research_type': self.research_type,
            'status': self.status,
            'progress': self.get_completion_percentage(),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None
        }

    def __repr__(self):
        return f'<Project {self.id}: {self.topic[:50]}...>'


class ProjectChapter(db.Model):
    __tablename__ = 'project_chapters'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)

    # Chapter Information
    chapter_name = db.Column(db.String(200), nullable=False)
    chapter_order = db.Column(db.Integer, nullable=False)
    chapter_content = db.Column(db.Text, nullable=True)
    word_count = db.Column(db.Integer, default=0, nullable=False)

    # Chapter Status
    status = db.Column(db.String(20), default='pending', nullable=False)  # pending, generating, completed, error

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    generated_at = db.Column(db.DateTime, nullable=True)

    def calculate_word_count(self):
        """Calculate and update word count"""
        if self.chapter_content:
            self.word_count = len(self.chapter_content.split())
        else:
            self.word_count = 0
        return self.word_count

    def __repr__(self):
        return f'<ProjectChapter {self.id}: {self.chapter_name}>'


class ProjectHistory(db.Model):
    __tablename__ = 'project_history'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)

    # Conversation Data
    conversation_data = db.Column(db.Text, nullable=False)  # JSON string of conversation history
    session_id = db.Column(db.String(100), nullable=False)  # Unique session identifier

    # Generation Context
    generation_phase = db.Column(db.String(50), nullable=False)  # initial, correction, refinement
    chapter_generated = db.Column(db.String(200), nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def set_conversation_data(self, conversation_list):
        """Store conversation data as JSON"""
        self.conversation_data = json.dumps(conversation_list)

    def get_conversation_data(self):
        """Retrieve conversation data from JSON"""
        try:
            return json.loads(self.conversation_data)
        except (json.JSONDecodeError, TypeError):
            return []

    def __repr__(self):
        return f'<ProjectHistory {self.id}: {self.session_id}>'


class ProjectCorrection(db.Model):
    __tablename__ = 'project_corrections'

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey('projects.id'), nullable=False)

    # Correction Information
    feedback_text = db.Column(db.Text, nullable=False)
    correction_type = db.Column(db.String(50), nullable=False)  # chapter_specific, general, format
    target_chapter = db.Column(db.String(200), nullable=True)  # Specific chapter if applicable

    # Correction Status
    status = db.Column(db.String(20), default='pending', nullable=False)  # pending, processing, completed, failed

    # Results
    corrected_content = db.Column(db.Text, nullable=True)
    correction_notes = db.Column(db.Text, nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    processed_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f'<ProjectCorrection {self.id}: {self.correction_type}>'


class UserCredits(db.Model):
    __tablename__ = 'user_credits'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)

    # Credits Information
    credits = db.Column(db.Integer, default=0, nullable=False)
    total_purchased = db.Column(db.Integer, default=0, nullable=False)
    total_used = db.Column(db.Integer, default=0, nullable=False)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def add_credits(self, amount, from_purchase=True):
        """Add credits to user account"""
        self.credits += amount
        if from_purchase:
            self.total_purchased += amount
        self.updated_at = datetime.utcnow()

    def deduct_credits(self, amount):
        """Deduct credits from user account"""
        if self.credits >= amount:
            self.credits -= amount
            self.total_used += amount
            self.updated_at = datetime.utcnow()
            return True
        return False

    def has_sufficient_credits(self, amount=1):
        """Check if user has sufficient credits"""
        return self.credits >= amount

    def __repr__(self):
        return f'<UserCredits {self.user_id}: {self.credits} credits>'


class UniversityGuideline(db.Model):
    __tablename__ = 'university_guidelines'

    id = db.Column(db.Integer, primary_key=True)

    # University Information
    university_name = db.Column(db.String(200), nullable=False, unique=True)
    university_code = db.Column(db.String(20), nullable=False, unique=True)

    # Guideline Details
    chapter_structure = db.Column(db.Text, nullable=False)  # JSON string of chapter structure
    formatting_rules = db.Column(db.Text, nullable=True)  # JSON string of formatting rules
    word_count_guidelines = db.Column(db.Text, nullable=True)  # JSON string of word count per chapter

    # Reference Style
    reference_style = db.Column(db.String(20), default='APA', nullable=False)

    # Status
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def get_chapter_structure(self):
        """Get chapter structure as Python object"""
        try:
            return json.loads(self.chapter_structure)
        except (json.JSONDecodeError, TypeError):
            return []

    def set_chapter_structure(self, structure_list):
        """Set chapter structure from Python object"""
        self.chapter_structure = json.dumps(structure_list)

    def get_formatting_rules(self):
        """Get formatting rules as Python object"""
        try:
            return json.loads(self.formatting_rules) if self.formatting_rules else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    def set_formatting_rules(self, rules_dict):
        """Set formatting rules from Python object"""
        self.formatting_rules = json.dumps(rules_dict)

    def get_word_count_guidelines(self):
        """Get word count guidelines as Python object"""
        try:
            return json.loads(self.word_count_guidelines) if self.word_count_guidelines else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    def set_word_count_guidelines(self, guidelines_dict):
        """Set word count guidelines from Python object"""
        self.word_count_guidelines = json.dumps(guidelines_dict)

    def __repr__(self):
        return f'<UniversityGuideline {self.university_name}>'
