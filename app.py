from flask import Flask, render_template, redirect, url_for, flash, jsonify, current_app, send_file
from flask_login import LoginManager, current_user, login_required
from datetime import datetime
from database import db, init_db
from config import get_config
from markupsafe import Markup
import re

# Initialize extensions
login_manager = LoginManager()

def markdown_filter(text):
    """Convert basic markdown text to HTML without external dependencies"""
    if not text:
        return ""

    html = text

    # Convert headings with proper spacing
    html = re.sub(r'^# (.*?)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.*?)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^### (.*?)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^#### (.*?)$', r'<h4>\1</h4>', html, flags=re.MULTILINE)
    html = re.sub(r'^##### (.*?)$', r'<h5>\1</h5>', html, flags=re.MULTILINE)
    html = re.sub(r'^###### (.*?)$', r'<h6>\1</h6>', html, flags=re.MULTILINE)

    # Convert bold text (handle nested formatting)
    html = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'__(.*?)__', r'<strong>\1</strong>', html)

    # Convert italic text
    html = re.sub(r'\*(.*?)\*', r'<em>\1</em>', html)
    html = re.sub(r'_(.*?)_', r'<em>\1</em>', html)

    # Process lists with proper nesting and formatting
    lines = html.split('\n')
    processed_lines = []
    in_ul = False
    in_ol = False
    list_stack = []  # Track nested lists

    for line in lines:
        stripped = line.strip()
        
        # Handle unordered lists
        if stripped.startswith('- ') or stripped.startswith('* '):
            if in_ol:
                processed_lines.append('</ol>')
                in_ol = False
            if not in_ul:
                processed_lines.append('<ul>')
                in_ul = True
            item_text = stripped[2:].strip()
            # Process nested formatting within list items
            item_text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', item_text)
            item_text = re.sub(r'\*(.*?)\*', r'<em>\1</em>', item_text)
            processed_lines.append(f'<li>{item_text}</li>')
            
        # Handle ordered lists
        elif re.match(r'^\d+\. ', stripped):
            if in_ul:
                processed_lines.append('</ul>')
                in_ul = False
            if not in_ol:
                processed_lines.append('<ol>')
                in_ol = True
            item_text = re.sub(r'^\d+\. ', '', stripped)
            # Process nested formatting within list items
            item_text = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', item_text)
            item_text = re.sub(r'\*(.*?)\*', r'<em>\1</em>', item_text)
            processed_lines.append(f'<li>{item_text}</li>')
            
        else:
            if in_ul:
                processed_lines.append('</ul>')
                in_ul = False
            if in_ol:
                processed_lines.append('</ol>')
                in_ol = False
            if line.strip():  # Only add non-empty lines
                processed_lines.append(line)

    if in_ul:
        processed_lines.append('</ul>')
    if in_ol:
        processed_lines.append('</ol>')

    html = '\n'.join(processed_lines)

    # Convert tables with improved detection
    lines = html.split('\n')
    processed_lines = []
    in_table = False
    table_buffer = []

    for i, line in enumerate(lines):
        stripped = line.strip()
        
        # Check if line contains table markers
        if '|' in stripped and stripped.startswith('|') and stripped.endswith('|'):
            if not in_table:
                in_table = True
                table_buffer = []
            
            # Check if this is a separator line
            cells = [cell.strip() for cell in stripped.split('|')[1:-1]]
            is_separator = all(cell.replace('-', '').replace(' ', '').replace(':', '') == '' for cell in cells)
            
            if not is_separator:
                table_buffer.append(stripped)
            else:
                # Process the table buffer
                if table_buffer:
                    processed_lines.append('<table class="soft-table">')
                    processed_lines.append('<thead>')
                    
                    # Process header row
                    header_cells = [cell.strip() for cell in table_buffer[0].split('|')[1:-1]]
                    header_html = '<tr>' + ''.join(f'<th>{cell}</th>' for cell in header_cells) + '</tr>'
                    processed_lines.append(header_html)
                    processed_lines.append('</thead>')
                    processed_lines.append('<tbody>')
                    
                    # Process data rows
                    for row in table_buffer[1:]:
                        cells = [cell.strip() for cell in row.split('|')[1:-1]]
                        row_html = '<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
                        processed_lines.append(row_html)
                    
                    processed_lines.append('</tbody>')
                    processed_lines.append('</table>')
                    
                    table_buffer = []
                    in_table = False
        else:
            if in_table and table_buffer:
                # Process remaining table buffer
                processed_lines.append('<table class="soft-table">')
                processed_lines.append('<tbody>')
                
                for row in table_buffer:
                    cells = [cell.strip() for cell in row.split('|')[1:-1]]
                    row_html = '<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
                    processed_lines.append(row_html)
                
                processed_lines.append('</tbody>')
                processed_lines.append('</table>')
                
                table_buffer = []
                in_table = False
            
            processed_lines.append(line)

    # Handle any remaining table
    if in_table and table_buffer:
        processed_lines.append('<table class="soft-table">')
        processed_lines.append('<tbody>')
        
        for row in table_buffer:
            cells = [cell.strip() for cell in row.split('|')[1:-1]]
            row_html = '<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
            processed_lines.append(row_html)
        
        processed_lines.append('</tbody>')
        processed_lines.append('</table>')

    html = '\n'.join(processed_lines)

    # Convert line breaks to paragraphs with better spacing
    lines = html.split('\n')
    paragraph_html = []
    current_para = []

    for line in lines:
        line_stripped = line.strip()

        # Check if line is a block element
        is_block_line = any(line_stripped.startswith(tag) for tag in [
            '<h1>', '<h2>', '<h3>', '<h4>', '<h5>', '<h6>',
            '<ul>', '<ol>', '</ul>', '</ol>', '<table>', '</table>',
            '<li>', '<tr>', '<th>', '<td>', '<thead>', '<tbody>',
            '</thead>', '</tbody>', '<p>', '</p>'
        ])

        if is_block_line:
            # If we have accumulated paragraph content, wrap it
            if current_para:
                para_content = ' '.join(current_para).strip()
                if para_content:
                    paragraph_html.append(f'<p>{para_content}</p>')
                current_para = []
            # Add the block element
            paragraph_html.append(line)
        elif line_stripped:
            # Accumulate regular text
            current_para.append(line_stripped)
        else:
            # Empty line - end current paragraph if any
            if current_para:
                para_content = ' '.join(current_para).strip()
                if para_content:
                    paragraph_html.append(f'<p>{para_content}</p>')
                current_para = []

    # Handle any remaining paragraph content
    if current_para:
        para_content = ' '.join(current_para).strip()
        if para_content:
            paragraph_html.append(f'<p>{para_content}</p>')

    html = '\n'.join(paragraph_html)

    # Add proper spacing between sections
    html = re.sub(r'(</h[1-6]>)(<h[1-6]>)', r'\1\n\n\2', html)
    html = re.sub(r'(</p>)(<h[1-6]>)', r'\1\n\n\2', html)
    html = re.sub(r'(</ul>)(<h[1-6]>)', r'\1\n\n\2', html)
    html = re.sub(r'(</ol>)(<h[1-6]>)', r'\1\n\n\2', html)
    html = re.sub(r'(</table>)(<h[1-6]>)', r'\1\n\n\2', html)

    # Return as safe HTML
    return Markup(html)

def create_app():
    app = Flask(__name__)

    # Load configuration
    app.config.from_object(get_config())

    init_db(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'info'

    # Import models
    from modules.auth.models import User
    from modules.projects.models import Project, ProjectHistory, UserCredits
    from modules.payments.models import Transaction

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Register blueprints
    from modules.auth import auth_bp
    from modules.payments import payments_bp
    from modules.projects import projects_bp

    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(payments_bp, url_prefix='/payments')
    app.register_blueprint(projects_bp, url_prefix='/projects')

    # Register template filters
    app.jinja_env.filters['markdown'] = markdown_filter


    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/dashboard')
    @login_required
    def dashboard():
        user_projects = Project.query.filter_by(user_id=current_user.id).order_by(Project.created_at.desc()).limit(5).all()
        user_projects_count = Project.query.filter_by(user_id=current_user.id).count()

        user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
        credits_balance = user_credits.credits if user_credits else 0

        return render_template('dashboard.html',
                             recent_projects=user_projects,
                             user_projects_count=user_projects_count,
                             credits=credits_balance)

    @app.route('/pricing')
    def pricing():
        return render_template('pricing.html')

    @app.route('/guidelines')
    def guidelines():
        return render_template('guidelines.html')

    @app.route('/favicon.ico')
    def favicon():
        return send_file('static/images/favicon.ico', mimetype='image/vnd.microsoft.icon')

    @app.route('/api/user/credits')
    @login_required
    def api_user_credits():
        user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
        credits_balance = user_credits.credits if user_credits else 0

        return jsonify({
            'success': True,
            'credits': credits_balance,
            'user_id': current_user.id
        })

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return render_template('errors/500.html'), 500
    @app.context_processor
    def inject_user_credits():
        if current_user.is_authenticated:
            user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
            credits_balance = user_credits.credits if user_credits else 0
            return dict(user_credits=credits_balance)
        return dict(user_credits=0)

    @app.context_processor
    def inject_current_year():
        return dict(current_year=datetime.now().year)

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
