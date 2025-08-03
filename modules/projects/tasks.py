"""
Background Task Manager for Project Generation

This module handles asynchronous project generation tasks with proper
Flask application context management.
"""

import threading
import logging
from datetime import datetime
from flask import current_app
from .generator import generate_project_content, process_project_correction
from .models import Project, ProjectCorrection
from database import db

logger = logging.getLogger(__name__)


class ProjectGenerationTask:
    """Handles background project generation with proper Flask context"""

    def __init__(self, app, project_id):
        self.app = app
        self.project_id = project_id
        self.thread = None

    def start(self):
        """Start the background generation task"""
        if self.thread and self.thread.is_alive():
            logger.warning(f"Generation task for project {self.project_id} is already running")
            return False

        self.thread = threading.Thread(
            target=self._run_generation,
            name=f"ProjectGeneration-{self.project_id}"
        )
        self.thread.daemon = True
        self.thread.start()

        logger.info(f"Started background generation for project {self.project_id}")
        return True

    def _run_generation(self):
        """Run the generation process with proper Flask context"""
        try:
            with self.app.app_context():
                logger.info(f"Starting generation for project {self.project_id}")

                # Update project status to generating
                project = Project.query.get(self.project_id)
                if not project:
                    logger.error(f"Project {self.project_id} not found")
                    return False

                project.status = 'generating'
                db.session.commit()

                # Run the actual generation
                success = generate_project_content(self.project_id)

                # Ensure project status is properly updated after generation
                project = Project.query.get(self.project_id)
                if project:
                    if success:
                        # Double-check that status was set to completed
                        if project.status != 'completed':
                            project.status = 'completed'
                            project.progress = 100
                            if not project.completed_at:
                                from datetime import datetime
                                project.completed_at = datetime.utcnow()
                            db.session.commit()
                        logger.info(f"Successfully completed generation for project {self.project_id}")
                    else:
                        # Ensure status is set to error
                        if project.status != 'error':
                            project.status = 'error'
                            db.session.commit()
                        logger.error(f"Generation failed for project {self.project_id}")

                # Force a database session refresh to ensure changes are visible
                db.session.refresh(project)

                return success

        except Exception as e:
            logger.error(f"Exception in generation task for project {self.project_id}: {str(e)}")

            # Try to update project status to error
            try:
                with self.app.app_context():
                    project = Project.query.get(self.project_id)
                    if project:
                        project.status = 'error'
                        project.progress = 0
                        db.session.commit()
                        # Force refresh to ensure changes are visible
                        db.session.refresh(project)
                        logger.info(f"Updated project {self.project_id} status to 'error' after exception")
            except Exception as db_error:
                logger.error(f"Failed to update project status after error: {str(db_error)}")

            return False


class ProjectCorrectionTask:
    """Handles background project correction with proper Flask context"""

    def __init__(self, app, correction_id):
        self.app = app
        self.correction_id = correction_id
        self.thread = None

    def start(self):
        """Start the background correction task"""
        if self.thread and self.thread.is_alive():
            logger.warning(f"Correction task for correction {self.correction_id} is already running")
            return False

        self.thread = threading.Thread(
            target=self._run_correction,
            name=f"ProjectCorrection-{self.correction_id}"
        )
        self.thread.daemon = True
        self.thread.start()

        logger.info(f"Started background correction for correction {self.correction_id}")
        return True

    def _run_correction(self):
        """Run the correction process with proper Flask context"""
        try:
            with self.app.app_context():
                logger.info(f"Starting correction processing for correction {self.correction_id}")

                # Update correction status to processing
                correction = ProjectCorrection.query.get(self.correction_id)
                if not correction:
                    logger.error(f"Correction {self.correction_id} not found")
                    return False

                correction.status = 'processing'
                if correction.project:
                    correction.project.status = 'correcting'
                db.session.commit()

                # Run the actual correction processing
                success = process_project_correction(self.correction_id)

                # Ensure correction status is properly updated after processing
                correction = ProjectCorrection.query.get(self.correction_id)
                if correction:
                    if success:
                        if correction.status != 'completed':
                            correction.status = 'completed'
                            correction.processed_at = datetime.utcnow()
                            if correction.project:
                                correction.project.status = 'completed'
                            db.session.commit()
                        logger.info(f"Successfully completed correction processing for correction {self.correction_id}")
                    else:
                        if correction.status != 'failed':
                            correction.status = 'failed'
                            if correction.project:
                                correction.project.status = 'completed'  # Revert to completed
                            db.session.commit()
                        logger.error(f"Correction processing failed for correction {self.correction_id}")

                # Force a database session refresh to ensure changes are visible
                db.session.refresh(correction)

                return success

        except Exception as e:
            logger.error(f"Exception in correction task for correction {self.correction_id}: {str(e)}")

            # Try to update correction status to failed
            try:
                with self.app.app_context():
                    correction = ProjectCorrection.query.get(self.correction_id)
                    if correction:
                        correction.status = 'failed'
                        correction.correction_notes = f"Processing error: {str(e)}"
                        if correction.project:
                            correction.project.status = 'completed'
                        db.session.commit()
                        # Force refresh to ensure changes are visible
                        db.session.refresh(correction)
                        logger.info(f"Updated correction {self.correction_id} status to 'failed' after exception")
            except Exception as db_error:
                logger.error(f"Failed to update correction status after error: {str(db_error)}")

            return False


class TaskManager:
    """Manages background tasks for the application"""

    def __init__(self):
        self.active_tasks = {}
        self.active_correction_tasks = {}

    def start_project_generation(self, project_id):
        """Start a project generation task"""
        try:
            # Get the current Flask app - handle case where we're outside request context
            try:
                app = current_app._get_current_object()
            except RuntimeError:
                # We're outside application context, try to get app from import
                from flask import Flask
                # Try to find the app instance
                app = None
                for obj in globals().values():
                    if isinstance(obj, Flask):
                        app = obj
                        break

                if not app:
                    # Import and create app if needed
                    from app import create_app
                    app = create_app()

                logger.info(f"Created app context for background task (project {project_id})")

            # Check if task is already running
            if project_id in self.active_tasks:
                task = self.active_tasks[project_id]
                if task.thread and task.thread.is_alive():
                    logger.warning(f"Generation task for project {project_id} is already running")
                    return False

            # Create and start new task
            task = ProjectGenerationTask(app, project_id)
            success = task.start()

            if success:
                self.active_tasks[project_id] = task

            return success

        except Exception as e:
            logger.error(f"Failed to start generation task for project {project_id}: {str(e)}")
            return False

    def start_correction_processing(self, correction_id):
        """Start a correction processing task"""
        try:
            # Get the current Flask app - handle case where we're outside request context
            try:
                app = current_app._get_current_object()
            except RuntimeError:
                # We're outside application context, try to get app from import
                from flask import Flask
                # Try to find the app instance
                app = None
                for obj in globals().values():
                    if isinstance(obj, Flask):
                        app = obj
                        break

                if not app:
                    # Import and create app if needed
                    from app import create_app
                    app = create_app()

                logger.info(f"Created app context for background correction task (correction {correction_id})")

            # Check if task is already running
            if correction_id in self.active_correction_tasks:
                task = self.active_correction_tasks[correction_id]
                if task.thread and task.thread.is_alive():
                    logger.warning(f"Correction task for correction {correction_id} is already running")
                    return False

            # Create and start new task
            task = ProjectCorrectionTask(app, correction_id)
            success = task.start()

            if success:
                self.active_correction_tasks[correction_id] = task

            return success

        except Exception as e:
            logger.error(f"Failed to start correction task for correction {correction_id}: {str(e)}")
            return False

    def get_task_status(self, project_id):
        """Get the status of a generation task"""
        if project_id not in self.active_tasks:
            return 'not_found'

        task = self.active_tasks[project_id]
        if not task.thread:
            return 'not_started'

        if task.thread.is_alive():
            return 'running'
        else:
            return 'completed'

    def get_correction_task_status(self, correction_id):
        """Get the status of a correction task"""
        if correction_id not in self.active_correction_tasks:
            return 'not_found'

        task = self.active_correction_tasks[correction_id]
        if not task.thread:
            return 'not_started'

        if task.thread.is_alive():
            return 'running'
        else:
            return 'completed'

    def cleanup_completed_tasks(self):
        """Remove completed tasks from active tasks list"""
        completed_tasks = []
        for project_id, task in self.active_tasks.items():
            if not task.thread or not task.thread.is_alive():
                completed_tasks.append(project_id)

        for project_id in completed_tasks:
            del self.active_tasks[project_id]

        completed_correction_tasks = []
        for correction_id, task in self.active_correction_tasks.items():
            if not task.thread or not task.thread.is_alive():
                completed_correction_tasks.append(correction_id)

        for correction_id in completed_correction_tasks:
            del self.active_correction_tasks[correction_id]

        total_cleaned = len(completed_tasks) + len(completed_correction_tasks)
        if total_cleaned > 0:
            logger.info(f"Cleaned up {len(completed_tasks)} generation tasks and {len(completed_correction_tasks)} correction tasks")

    def get_active_task_count(self):
        """Get the number of currently active tasks"""
        active_count = 0
        for task in self.active_tasks.values():
            if task.thread and task.thread.is_alive():
                active_count += 1

        for task in self.active_correction_tasks.values():
            if task.thread and task.thread.is_alive():
                active_count += 1

        return active_count


# Global task manager instance
task_manager = TaskManager()


def start_project_generation_task(project_id):
    """
    Convenience function to start a project generation task

    Args:
        project_id (int): The ID of the project to generate

    Returns:
        bool: True if task started successfully, False otherwise
    """
    try:
        return task_manager.start_project_generation(project_id)
    except Exception as e:
        logger.error(f"Failed to start project generation task for project {project_id}: {str(e)}")
        return False


def get_generation_task_status(project_id):
    """
    Get the status of a generation task

    Args:
        project_id (int): The ID of the project

    Returns:
        str: Task status ('not_found', 'not_started', 'running', 'completed')
    """
    return task_manager.get_task_status(project_id)


def cleanup_tasks():
    """Clean up completed tasks"""
    task_manager.cleanup_completed_tasks()


def get_active_generation_count():
    """Get the number of currently active generation tasks"""
    return task_manager.get_active_task_count()


def start_correction_processing_task(correction_id):
    """
    Convenience function to start a correction processing task

    Args:
        correction_id (int): The ID of the correction to process

    Returns:
        bool: True if task started successfully, False otherwise
    """
    try:
        return task_manager.start_correction_processing(correction_id)
    except Exception as e:
        logger.error(f"Failed to start correction processing task for correction {correction_id}: {str(e)}")
        return False


def get_correction_task_status(correction_id):
    """
    Get the status of a correction task

    Args:
        correction_id (int): The ID of the correction

    Returns:
        str: Task status ('not_found', 'not_started', 'running', 'completed')
    """
    return task_manager.get_correction_task_status(correction_id)
