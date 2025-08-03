from flask import render_template, redirect, url_for, flash, request, current_app, jsonify, send_file
from flask_login import login_required, current_user
from . import projects_bp
from .models import Project, ProjectChapter, ProjectHistory, UserCredits
from .generator import generate_project_content, create_word_document
from .tasks import start_project_generation_task, start_correction_processing_task
from database import db
from datetime import datetime
import json
import io
from werkzeug.utils import secure_filename
import threading

# Import quota management utilities
try:
    import sys
    import os
    sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from check_api_quota import is_quota_available, check_quota_quickly, get_rate_limit_delay
    QUOTA_CHECK_AVAILABLE = True
except ImportError:
    QUOTA_CHECK_AVAILABLE = False

@projects_bp.route('/generate', methods=['GET', 'POST'])
@login_required
def generate():
    """Generate a new project"""
    if request.method == 'GET':
        # Check user credits
        user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
        credits_balance = user_credits.credits if user_credits else 0

        if credits_balance < 1:
            flash('You need at least 1 credit to generate a project. Please purchase credits first.', 'error')
            return redirect(url_for('payments.buy_credits'))

        return render_template('projects/generate.html', credits=credits_balance)

    # Handle POST request
    try:
        # Validate required fields
        required_fields = ['topic', 'student_name', 'school', 'subject', 'supervisor_name', 'degree_type', 'research_type']
        for field in required_fields:
            if not request.form.get(field):
                flash(f'{field.replace("_", " ").title()} is required.', 'error')
                return redirect(url_for('projects.generate'))

        # Check if user has sufficient credits
        user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
        if not user_credits or user_credits.credits < 1:
            flash('Insufficient credits. Please purchase credits first.', 'error')
            return redirect(url_for('payments.buy_credits'))

        # Deduct credit
        if not user_credits.deduct_credits(1):
            flash('Failed to deduct credits. Please try again.', 'error')
            return redirect(url_for('projects.generate'))

        # Create new project
        project = Project(
            user_id=current_user.id,
            topic=request.form['topic'],
            student_name=request.form['student_name'],
            school=request.form['school'],
            subject=request.form['subject'],
            supervisor_name=request.form['supervisor_name'],
            degree_type=request.form['degree_type'],
            research_type=request.form['research_type'],
            additional_instructions=request.form.get('additional_instructions', ''),
            status='generating'
        )

        db.session.add(project)
        db.session.commit()

        # Start project generation in background using task manager
        task_started = start_project_generation_task(project.id)
        if not task_started:
            flash('Failed to start project generation. Please try again.', 'error')
            return redirect(url_for('projects.generate'))

        flash('Project generation started! You will be redirected to track progress.', 'success')
        return redirect(url_for('projects.status', project_id=project.id))

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error generating project: {str(e)}')
        flash('An error occurred while starting project generation. Please try again.', 'error')
        return redirect(url_for('projects.generate'))

@projects_bp.route('/status/<int:project_id>')
@login_required
def status(project_id):
    """Check project generation status"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
    return render_template('projects/status.html', project=project)

@projects_bp.route('/view/<int:project_id>')
@login_required
def view(project_id):
    """View project details"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
    chapters = project.get_generated_chapters()
    return render_template('projects/view.html', project=project, chapters=chapters)

@projects_bp.route('/download/<int:project_id>')
@login_required
def download(project_id):
    """Download project as Word document"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()

    if not project.is_completed():
        flash('Project is not yet completed. Please wait for generation to finish.', 'error')
        return redirect(url_for('projects.view', project_id=project_id))

    try:
        # Create Word document
        doc = create_word_document(project)

        # Save to memory
        doc_buffer = io.BytesIO()
        doc.save(doc_buffer)
        doc_buffer.seek(0)

        # Generate filename
        filename = f"{project.student_name.replace(' ', '_')}_Project.docx"
        filename = secure_filename(filename)

        return send_file(
            doc_buffer,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )

    except Exception as e:
        current_app.logger.error(f'Error downloading project {project_id}: {str(e)}')
        flash('Error generating download. Please try again.', 'error')
        return redirect(url_for('projects.view', project_id=project_id))

@projects_bp.route('/correct/<int:project_id>', methods=['GET', 'POST'])
@login_required
def correct(project_id):
    """Submit corrections for a project"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()

    if request.method == 'GET':
        return render_template('projects/correct.html', project=project)

    try:
        feedback_text = request.form.get('feedback_text')
        if not feedback_text:
            flash('Please provide feedback for corrections.', 'error')
            return redirect(url_for('projects.correct', project_id=project_id))

        # Create correction request
        from .models import ProjectCorrection
        correction = ProjectCorrection(
            project_id=project.id,
            feedback_text=feedback_text,
            correction_type=request.form.get('correction_type', 'general'),
            target_chapter=request.form.get('target_chapter'),
            status='pending'
        )

        db.session.add(correction)
        db.session.commit()

        # Check API quota before starting processing
        if QUOTA_CHECK_AVAILABLE:
            if not is_quota_available():
                quota_status = check_quota_quickly()
                if quota_status.get('remaining_quota', {}).get('daily_requests', 0) <= 0:
                    flash('Correction request submitted successfully! However, the daily API quota has been exceeded. Processing will begin tomorrow when the quota resets, or you can upgrade to a paid plan for immediate processing.', 'warning')
                    return redirect(url_for('projects.view', project_id=project_id))
                else:
                    flash('Correction request submitted successfully! Processing may be delayed due to rate limiting.', 'info')

        # Start correction processing in background
        task_started = start_correction_processing_task(correction.id)
        if task_started:
            flash('Correction request submitted successfully! Processing has started automatically.', 'success')
        else:
            flash('Correction request submitted successfully! Processing will begin shortly.', 'info')

        return redirect(url_for('projects.view', project_id=project_id))

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error submitting correction for project {project_id}: {str(e)}')
        flash('Error submitting correction. Please try again.', 'error')
        return redirect(url_for('projects.correct', project_id=project_id))

@projects_bp.route('/history')
@login_required
def history():
    """View user's project history"""
    page = request.args.get('page', 1, type=int)
    projects = Project.query.filter_by(user_id=current_user.id)\
                           .order_by(Project.created_at.desc())\
                           .paginate(page=page, per_page=10, error_out=False)

    return render_template('projects/history.html', projects=projects)

@projects_bp.route('/delete/<int:project_id>', methods=['POST'])
@login_required
def delete(project_id):
    """Delete a project"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()

    try:
        db.session.delete(project)
        db.session.commit()
        flash('Project deleted successfully.', 'success')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error deleting project {project_id}: {str(e)}')
        flash('Error deleting project. Please try again.', 'error')

    return redirect(url_for('projects.history'))

# API Routes for AJAX requests
@projects_bp.route('/api/progress/<int:project_id>')
@login_required
def api_progress(project_id):
    """Get project generation progress"""
    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()

    return jsonify({
        'status': project.status,
        'progress': project.get_completion_percentage(),
        'message': f'Project is {project.status}...'
    })

@projects_bp.route('/api/generate', methods=['POST'])
@login_required
def api_generate():
    """API endpoint for project generation"""
    try:
        data = request.get_json()

        # Validate data
        required_fields = ['topic', 'student_name', 'school', 'subject', 'supervisor_name', 'degree_type', 'research_type']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'success': False, 'message': f'{field} is required'}), 400

        # Check credits
        user_credits = UserCredits.query.filter_by(user_id=current_user.id).first()
        if not user_credits or user_credits.credits < 1:
            return jsonify({'success': False, 'message': 'Insufficient credits'}), 400

        # Deduct credit and create project
        user_credits.deduct_credits(1)

        project = Project(
            user_id=current_user.id,
            topic=data['topic'],
            student_name=data['student_name'],
            school=data['school'],
            subject=data['subject'],
            supervisor_name=data['supervisor_name'],
            degree_type=data['degree_type'],
            research_type=data['research_type'],
            additional_instructions=data.get('additional_instructions', ''),
            status='generating'
        )

        db.session.add(project)
        db.session.commit()

        # Start project generation in background using task manager
        task_started = start_project_generation_task(project.id)
        if not task_started:
            return jsonify({'success': False, 'message': 'Failed to start project generation'}), 500

        return jsonify({
            'success': True,
            'project_id': project.id,
            'message': 'Project generation started'
        })

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'API generation error: {str(e)}')
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@projects_bp.route('/api/correction/status/<int:correction_id>')
@login_required
def api_correction_status(correction_id):
    """Get correction processing status"""
    try:
        from .models import ProjectCorrection
        correction = ProjectCorrection.query.get_or_404(correction_id)

        # Verify user owns the project
        if correction.project.user_id != current_user.id:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 403

        return jsonify({
            'success': True,
            'correction_id': correction.id,
            'status': correction.status,
            'correction_type': correction.correction_type,
            'target_chapter': correction.target_chapter,
            'feedback_text': correction.feedback_text,
            'correction_notes': correction.correction_notes,
            'created_at': correction.created_at.isoformat() if correction.created_at else None,
            'processed_at': correction.processed_at.isoformat() if correction.processed_at else None
        })

    except Exception as e:
        current_app.logger.error(f'Error fetching correction status: {str(e)}')
        return jsonify({'success': False, 'message': 'Failed to fetch correction status'}), 500

@projects_bp.route('/api/corrections/<int:project_id>')
@login_required
def api_project_corrections(project_id):
    """Get all corrections for a project"""
    try:
        project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
        corrections = project.corrections

        corrections_data = []
        for correction in corrections:
            corrections_data.append({
                'id': correction.id,
                'status': correction.status,
                'correction_type': correction.correction_type,
                'target_chapter': correction.target_chapter,
                'feedback_text': correction.feedback_text[:200] + '...' if len(correction.feedback_text) > 200 else correction.feedback_text,
                'correction_notes': correction.correction_notes,
                'created_at': correction.created_at.isoformat() if correction.created_at else None,
                'processed_at': correction.processed_at.isoformat() if correction.processed_at else None
            })

        return jsonify({
            'success': True,
            'project_id': project_id,
            'corrections': corrections_data,
            'total_corrections': len(corrections_data)
        })

    except Exception as e:
        current_app.logger.error(f'Error fetching project corrections: {str(e)}')
        return jsonify({'success': False, 'message': 'Failed to fetch corrections'}), 500

# The create_word_document function is now imported from generator.py
