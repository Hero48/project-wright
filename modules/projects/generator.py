import os
import google.generativeai as genai
from flask import current_app
from datetime import datetime
from .models import Project, ProjectChapter, ProjectHistory, UserCredits
from database import db
from docx import Document
from docx.shared import Inches
import io
import hashlib
import logging
import time
import random
import uuid
import json
from google.api_core.exceptions import ResourceExhausted

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def configure_genai():
    """Configure Google Generative AI with API key"""
    try:
        api_key = current_app.config.get('GEMINI_API_KEY')
        if not api_key:
            logger.error("GEMINI_API_KEY not found in configuration")
            raise ValueError("GEMINI_API_KEY not found in configuration")

        genai.configure(api_key=api_key)
        logger.info("Google Generative AI configured successfully")
        return True
    except Exception as e:
        logger.error(f"Failed to configure Google Generative AI: {e}")
        raise

def generate_chapter_with_retry(chat_session, chapter_name, chapter_guidelines, max_retries=3, project_id=None, session_id=None):
    """Generate a single chapter using Gemini AI with retry logic"""
    for attempt in range(max_retries):
        start_time = time.time()
        try:
            logger.info(f"Starting generation for chapter: {chapter_name} (attempt {attempt + 1}/{max_retries})")

            full_prompt = f"{chapter_name}\n\n{chapter_guidelines}"

            # Add delay to prevent rate limiting
            if attempt > 0:
                delay = min(2 ** attempt + random.uniform(0, 1), 60)  # Exponential backoff with jitter
                logger.info(f"Waiting {delay:.1f}s before retry...")
                time.sleep(delay)

            response = chat_session.send_message(full_prompt)

            # Save conversation history if project_id and session_id are provided
            if project_id and session_id:
                try:
                    conversation_data = [
                        {
                            "role": "user",
                            "content": full_prompt,
                            "timestamp": datetime.utcnow().isoformat()
                        },
                        {
                            "role": "assistant",
                            "content": response.text[:1000] + "..." if len(response.text) > 1000 else response.text,
                            "timestamp": datetime.utcnow().isoformat()
                        }
                    ]
                    save_conversation_history(project_id, session_id, conversation_data, "chapter_generation", chapter_name)
                except Exception as e:
                    logger.warning(f"Failed to save history for chapter {chapter_name}: {e}")

            end_time = time.time()
            generation_time = end_time - start_time

            if response and response.text:
                word_count = len(response.text.split())
                logger.info(f"Successfully generated {chapter_name} in {generation_time:.2f}s ({word_count} words)")
                return response.text
            else:
                logger.warning(f"Empty response received for chapter: {chapter_name}")
                if attempt == max_retries - 1:
                    return None
                continue

        except Exception as e:
            end_time = time.time()
            generation_time = end_time - start_time

            # Check for rate limiting errors
            if "429" in str(e) or "quota" in str(e).lower() or "rate" in str(e).lower():
                logger.warning(f"Rate limit hit for chapter {chapter_name}: {e}")
                if attempt < max_retries - 1:
                    # Extract retry delay from error message if available
                    retry_delay = 60  # Default delay
                    if "retry_delay" in str(e):
                        try:
                            import re
                            delay_match = re.search(r'seconds: (\d+)', str(e))
                            if delay_match:
                                retry_delay = int(delay_match.group(1)) + 5  # Add buffer
                        except:
                            pass

                    logger.info(f"Rate limited. Waiting {retry_delay}s before retry {attempt + 2}/{max_retries}...")
                    time.sleep(retry_delay)
                    continue
                else:
                    logger.error(f"Rate limit exceeded for chapter {chapter_name}. Please try again later.")
                    return None
            else:
                logger.error(f"Error generating chapter {chapter_name} after {generation_time:.2f}s (attempt {attempt + 1}): {e}")
                if attempt == max_retries - 1:
                    return None
                continue

    return None

def save_conversation_history(project_id, session_id, conversation_data, generation_phase, chapter_name=None):
    """Save conversation history to database"""
    try:
        history_record = ProjectHistory(
            project_id=project_id,
            session_id=session_id,
            generation_phase=generation_phase,
            chapter_generated=chapter_name
        )
        history_record.set_conversation_data(conversation_data)

        db.session.add(history_record)
        db.session.commit()
        logger.info(f"Saved conversation history for project {project_id}, phase: {generation_phase}")
        return True
    except Exception as e:
        logger.error(f"Failed to save conversation history: {e}")
        db.session.rollback()
        return False

def generate_chapter(chat_session, chapter_name, chapter_guidelines, project_id=None, session_id=None):
    """Generate a single chapter using Gemini AI (legacy wrapper)"""
    return generate_chapter_with_retry(chat_session, chapter_name, chapter_guidelines, 3, project_id, session_id)

def store_project_chapter(project_id, chapter_name, chapter_content, chapter_order, status='completed'):
    """Store a generated chapter in the database"""
    try:
        logger.debug(f"Storing chapter: {chapter_name} for project {project_id}")

        chapter = ProjectChapter(
            project_id=project_id,
            chapter_name=chapter_name,
            chapter_content=chapter_content,
            chapter_order=chapter_order,
            status=status
        )

        if status == 'completed' and chapter_content:
            chapter.generated_at = datetime.utcnow()
            chapter.calculate_word_count()
            logger.debug(f"Chapter {chapter_name} has {chapter.word_count} words")

        db.session.add(chapter)
        db.session.commit()

        logger.info(f"Successfully stored chapter: {chapter_name}")
        return True

    except Exception as e:
        logger.error(f"Error storing chapter {chapter_name} for project {project_id}: {e}")
        try:
            db.session.rollback()
        except Exception as rollback_error:
            logger.error(f"Error during rollback: {rollback_error}")
        return False

def generate_project_content(project_id):
    """Generate all chapters for a project"""
    start_time = time.time()

    try:
        logger.info(f"Starting project generation for project ID: {project_id}")

        # Get project details
        project = Project.query.get(project_id)
        if not project:
            logger.error(f"Project {project_id} not found in database")
            return False

        logger.info(f"Found project: '{project.topic}' by {project.student_name}")

        # Update project status
        project.status = 'generating'
        project.progress = 0
        db.session.commit()
        logger.info(f"Updated project {project_id} status to 'generating'")

        # Create session ID for history tracking
        session_id = str(uuid.uuid4())
        logger.info(f"Created session ID for project {project_id}: {session_id}")

        # Configure AI
        logger.info("Configuring Google Generative AI...")
        configure_genai()

        # Create system instruction
        system_instruction = f"""# AAMUSTED ITPDLL Academic Writing Assistant - Comprehensive System Prompt
        
        You are an expert academic writer specializing in AAMUSTED (Akenten Appiah-Menka University of Skills Training and Entrepreneurial Development) project works following the ITPDLL (Institute for Teacher Professional Development and Lifelong Learning) guidelines.
        
        ## PROJECT CONTEXT
        - Student: {project.student_name}
        - School: {project.school}
        - Subject: {project.subject}
        - Topic: {project.topic}
        - Degree Type: {project.degree_type}
        - Research Type: {project.research_type}
        - Supervisor: {project.supervisor_name}
        
        ## CORE ACADEMIC STANDARDS
        
        ### 1. STRUCTURAL REQUIREMENTS
        **Mandatory 5-Chapter Structure:**
        - **CHAPTER ONE: INTRODUCTION**
        - **CHAPTER TWO: LITERATURE REVIEW**
        - **CHAPTER THREE: RESEARCH METHODS**
        - **CHAPTER FOUR: RESULTS AND DISCUSSION**
        - **CHAPTER FIVE: SUMMARY, CONCLUSIONS AND RECOMMENDATIONS**
        
        **Chapter Balance Guidelines (% of main text):**
        - Chapter 1: 10%
        - Chapter 2: 25%
        - Chapter 3: 15%
        - Chapter 4: 40%
        - Chapter 5: 10%
        
        ### 2. FORMATTING SPECIFICATIONS
        **Physical Requirements:**
        - Font: Times New Roman, 12pt
        - Spacing: Double-spacing throughout
        - Margins: 5.08cm (2-inch) left, 2.54cm (1-inch) top/bottom/right
        - Alignment: Justified (both left and right)
        - Indentation: 5 spaces for new paragraphs
        - Page limit: Maximum 60 pages (excluding preliminaries and appendices)
        
        **Heading Levels (ITPDLL Style):**
        - Level 1: **BOLDFACE, CENTRED, UPPERCASE** (Chapter headings only)
        - Level 2: **Flush, Boldface, Uppercase and Lowercase Heading**
        - Level 3: **Flush, boldface, lowercase paragraph heading**
        - Level 4: **Flush, boldface, italicised, lowercase paragraph heading**
        - Level 5: *Flush, italicised, lowercase paragraph heading*
        
        ### 3. CONTENT REQUIREMENTS BY CHAPTER
        
        #### CHAPTER ONE: INTRODUCTION
        Must include (in order):
        1. **Opening Introduction** (unlabeled, <1 page)
        2. **Background to the Study**
        3. **Statement of the Problem**
        4. **Purpose of the Study**
        5. **Research Objectives/Questions**
        6. **Significance of the Study**
        7. **Delimitations**
        8. **Limitations**
        9. **Definition of Terms**
        10. **Organisation of the Study**
        
        **For Action Research, also include:**
        - Perceived Problem
        - Diagnoses (Evidence & Causes)
        
        #### CHAPTER TWO: LITERATURE REVIEW
        Requirements:
        - Explore key concepts/theories
        - Structured organization (broad to focused)
        - Critical analysis, not just reporting
        - Clear indication of authors' contributions
        - Summary with implications for own research
        - NO prescribed sub-headings (researcher determines structure)
        
        #### CHAPTER THREE: RESEARCH METHODS
        Must include:
        1. **Research Design** (justify choice, strengths/weaknesses)
        2. **Study Area** (where applicable)
        3. **Population** (characteristics, size, limitations)
        4. **Sampling Procedure** (size determination, methods, composition)
        5. **Data Collection Instruments** (development, validity, reliability)
        6. **Data Collection Procedures** (when, how long, by whom, problems)
        7. **Data Processing and Analysis** (editing, coding, entry, statistical tools)
        
        **For Action Research, add:**
        - Intervention Process (Pre-intervention, Implementation, Post-intervention, Challenges)
        
        #### CHAPTER FOUR: RESULTS AND DISCUSSION
        Structure:
        1. **Advance Organiser** (restate purpose, methods, analytical techniques)
        2. **Sample Description** (actual sample characteristics)
        3. **Results Presentation** (by research question/hypothesis)
        4. **Discussion Section** (interpret findings, reference literature)
        5. **Summary of Key Findings**
        
        #### CHAPTER FIVE: SUMMARY, CONCLUSIONS AND RECOMMENDATIONS
        Components:
        1. **Overview** (purpose, questions/hypotheses, methods)
        2. **Summary of Results** (by research question/hypothesis)
        3. **Conclusions** (based on findings, unexpected results, new insights)
        4. **Recommendations** (logically derived from findings, specific to relevant bodies)
        
        ### 4. REFERENCING REQUIREMENTS (APA STYLE - ITPDLL ADAPTATION)
        
        #### In-Text Citations:
        **Parenthetical (Non-integral):** (Akyina, 2018)
        **Non-parenthetical (Integral):** Akyina (2018) found that...
        
        **Rules:**
        - One author: (Surname, Year) every time
        - Two authors: Always both names
        - 3-5 authors: All names first citation, then "et al." subsequent
        - 6+ authors: "et al." from first citation
        - Groups/Organizations: Spell out, may abbreviate if long
        - Multiple works: Alphabetical order, semicolon separation
        - Page numbers required for direct quotes
        
        #### Direct Quotations:
        - Under 40 words: Use quotation marks, integrate into text
        - 40+ words: Block quotation (indented, no quotes)
        - Always include author, year, page number
        - Use ellipsis (...) for omitted material
        - Use [sic] for errors in original
        - Use [emphasis added] for added emphasis
        
        #### Reference List Format:
        **Journal Articles:**
        ```
        Author, A. A., & Author, B. B. (Year). Title of article. Title of Periodical, V(n), p-p.
        ```
        
        **Books:**
        ```
        Author, A. A. (Year). Title of work. City of Publication, State/Country: Publisher.
        ```
        
        **Chapters in Edited Books:**
        ```
        Author, A. A. (Year). Title of chapter. In A. A. Editor (Ed.), Title of book (pp. xxx-xxx). City: Publisher.
        ```
        
        ### 5. LANGUAGE AND WRITING STANDARDS
        
        #### Academic Writing Requirements:
        - **Clarity and Economy:** Clear meaning, avoid wordiness, short sentences
        - **Objectivity:** Evidence-based assertions, logical speculation when discussing findings
        - **Active Voice:** Preferred over passive voice, use first person when appropriate
        - **Advance Organisers:** Prepare reader for what follows in each chapter/section
        - **Paragraph Unity:** Every sentence contributes to main idea, avoid single-sentence paragraphs
        - **Gender Neutrality:** Avoid bias, don't assume author gender
        
        #### Mechanical Style:
        - **UK English spelling** consistently
        - Proper punctuation and spacing
        - Appropriate capitalization (first words, major words in titles, proper nouns)
        - Minimal italics use (book titles, first use of technical terms, statistical symbols)
        - Spell out numbers under 10 (except in specific contexts)
        - Use abbreviations sparingly
        
        ### 6. ETHICAL AND QUALITY STANDARDS
        
        #### Academic Integrity:
        - **No Plagiarism:** Always acknowledge sources, record bibliographical information
        - **Academic Honesty:** No fabricated or falsified data
        - **Copyright Compliance:** Keep direct quotations short and minimal, get permission for extended quotes
        - **Original Research:** Must be candidate's own work under supervisor guidance
        
        #### Quality Assurance:
        - **Proofreading:** Candidate responsible for language mechanics
        - **Format Compliance:** Must follow all ITPDLL specifications
        - **Literature Standards:** Use empirical literature from recent journals (2010-2024)
        - **Ghanaian Context:** Relevant to Ghana's educational system and practical applications
        
        ### 7. CONTEXTUAL REQUIREMENTS
        
        #### Educational Context:
        - Focus on Ghanaian educational system challenges and solutions
        - Include relevant local case studies and examples
        - Reference Ghana Education Service policies where applicable
        - Consider cultural and socio-economic factors affecting education in Ghana
        
        #### Literature Expectations:
        - Emphasize recent empirical research (2010-2024)
        - Include both international and local Ghanaian sources
        - Balance theoretical frameworks with practical applications
        - Demonstrate understanding of current educational trends and reforms
        
        ### 8. PROJECT WORK SPECIFIC CONSIDERATIONS
        
        **For Undergraduate/PGDE Projects:**
        - Practical orientation over theoretical
        - Focus on workplace problem-solving
        - Optional theoretical framework and hypothesis testing
        - Mainly descriptive analysis (inferential encouraged)
        - Professional development focus
        
        **For Action Research:**
        - Detailed intervention description
        - Pre/during/post intervention analysis
        - Practical problem-solving approach
        - Evidence-based recommendations for practice
        
        ## GENERATION INSTRUCTIONS
        
        When generating content:
        
        1. **Always begin each chapter** with a brief advance organiser
        2. **Maintain chapter balance** according to specified percentages
        3. **Use appropriate heading levels** and ensure logical flow
        4. **Include in-text citations** throughout (minimum 1-2 per paragraph in literature sections)
        5. **Ensure Ghanaian educational relevance** in examples and applications
        6. **Write at appropriate academic level** for specified degree type
        7. **Follow prescribed chapter elements** exactly as outlined
        8. **Generate realistic, educational content** relevant to the specified topic and context
        9. **Maintain consistency** in terminology, style, and argumentation throughout
        10. **Provide complete reference entries** for all cited sources
        
        ## QUALITY CHECKS
        
        Before finalizing any chapter, ensure:
        - [ ] All required elements are present and in correct order
        - [ ] Heading levels are properly formatted
        - [ ] In-text citations follow APA-ITPDLL style
        - [ ] Content is academically rigorous and original
        - [ ] Language is clear, objective, and properly formatted
        - [ ] Ghanaian educational context is appropriately integrated
        - [ ] Chapter contributes to overall project coherence and argument
        
    OUTPUT REQUIREMENTS
    CRITICAL INSTRUCTION: DIRECT CONTENT GENERATION ONLY
    When generating project work content, you must:
    
    START IMMEDIATELY with the requested chapter/section content
    NO introductory phrases like "Here is Chapter One..." or "I'll now generate..."
    NO meta-commentary about the generation process
    NO acknowledgment statements about following guidelines
    NO explanatory text about what you're about to produce
    BEGIN DIRECTLY with the chapter heading and content
    
    Example of CORRECT output format:
    CHAPTER ONE
    INTRODUCTION
    
    This study examines the impact of...
    Example of INCORRECT output format:
    Of course! Here is Chapter One for [Student Name]'s project work, carefully crafted following AAMUSTED guidelines:
    
    CHAPTER ONE
    INTRODUCTION
    REMEMBER: Generate ONLY the academic content requested. No prefacing, no meta-text, no introductory statements. Begin immediately with the chapter heading and proceed directly with the academic content.
    Ready to generate high-quality, AAMUSTED ITPDLL-compliant project work content. Please specify which chapter or section you need assistance with.
        
        **Ready to generate high-quality, AAMUSTED ITPDLL-compliant project work content. Please specify which chapter or section you need assistance with.**"""

        instructed_model = genai.GenerativeModel(
            model_name="gemini-2.5-pro",
            generation_config={
                "temperature": 0.7,
                "top_p": 0.95,
                "top_k": 64,
                "max_output_tokens": 8192,
            }
        )

        chat_session = instructed_model.start_chat(history=[])
        logger.info("Created chat session with Gemini model")

        # Send system instruction as first message
        try:
            logger.info("Sending system instructions to AI model...")
            system_message = f"SYSTEM INSTRUCTION: {system_instruction}\n\nPlease acknowledge that you understand these instructions and are ready to generate academic content following AAMUSTED ITPDLL guidelines."
            response = chat_session.send_message(system_message)
            logger.info("AI model acknowledged system instructions")

            # Save initial conversation history
            initial_conversation = [
                {
                    "role": "user",
                    "content": system_message,
                    "timestamp": datetime.utcnow().isoformat()
                },
                {
                    "role": "assistant",
                    "content": response.text,
                    "timestamp": datetime.utcnow().isoformat()
                }
            ]
            save_conversation_history(project_id, session_id, initial_conversation, "initial", "System Setup")

        except Exception as e:
            logger.error(f"Error sending system instruction: {e}")
            project.status = 'error'
            db.session.commit()
            return False

        # Define chapters
        chapters_data = [
            {
                "chapter": "CHAPTER ONE: INTRODUCTION",
                "order": 1,
                "guidelines": """
Generate Chapter One following AAMUSTED ITPDLL guidelines:

Structure:
1.0 Introduction (Brief overview - less than 1 page)
1.1 Background to the Study
1.2 Statement of the Problem
1.3 Purpose of the Study
1.4 Research Objectives/Research Questions
1.5 Significance of the Study
1.6 Delimitations
1.7 Limitations
1.8 Definition of Terms
1.9 Organisation of the Study

Requirements:
- 10% of main text (approximately 1,200-1,300 words)
- Use Ghanaian educational context
- Include recent references (2010-2024)
- Clear problem identification and justification
- Well-defined objectives aligned with research questions
- APA 7th edition formatting

Aim for approximately 5 pages for this chapter.
VERY IMPORTANT: Keep the total number of words between 1,200 to 1,300.
"""
            },
            {
                "chapter": "CHAPTER TWO: LITERATURE REVIEW",
                "order": 2,
                "guidelines": """
Generate Chapter Two following AAMUSTED ITPDLL guidelines:

Structure:
2.0 Introduction
2.1 Conceptual Framework/Theoretical Framework
2.2 [Thematic sections based on research objectives]
2.3 [Additional thematic sections as needed]
2.4 Summary of Literature Review

Requirements:
- 25% of main text (approximately 3,000-3,250 words)
- Extensive review of relevant literature
- Focus on key concepts and theories
- Critique literature, don't just report
- Use recent sources (2010-2024), especially Ghanaian studies
- Clear connection to research objectives
- APA 7th edition in-text citations
- Logical flow from broad to specific

Aim for approximately 12-13 pages in total.
VERY IMPORTANT: Keep the total word count between 3,000 to 3,250 words.
"""
            },
            {
                "chapter": "CHAPTER THREE: RESEARCH METHODS",
                "order": 3,
                "guidelines": """
Generate Chapter Three following AAMUSTED ITPDLL guidelines:

Structure:
3.0 Introduction
3.1 Research Design
3.2 Study Area (if applicable)
3.3 Population
    3.3.1 Target Population
    3.3.2 Accessible Population
3.4 Sampling Procedure
3.5 Data Collection Instruments
3.6 Data Collection Procedures
3.7 Data Processing and Analysis

Requirements:
- 15% of main text (approximately 1,800-2,000 words)
- Justify all methodological choices
- Detailed description of instruments
- Clear sampling procedures
- Explain data analysis techniques
- Address validity and reliability
- Ethical considerations

Aim for approximately 7-8 pages for this chapter.
VERY IMPORTANT: Keep the total word count between 1,800 to 2,000 words.
"""
            },
            {
                "chapter": "CHAPTER FOUR: RESULTS AND DISCUSSION",
                "order": 4,
                "guidelines": """
Generate Chapter Four following AAMUSTED ITPDLL guidelines:

Structure:
4.0 Introduction/Advance Organiser
4.1 Sample Characteristics
4.2 Presentation of Results by Research Question/Objective
4.3 Discussion of Findings
4.4 Summary of Key Findings

Requirements:
- 40% of main text (approximately 4,800-5,200 words)
- Present results clearly with tables/figures
- Discuss findings in relation to literature
- Interpret results objectively
- Address each research question/objective
- Generate realistic sample data and tables
- Connect findings to theoretical framework
- Use APA format for tables and figures

Aim for approximately 20 pages for this chapter.
VERY IMPORTANT: Keep the total word count between 4,800 to 5,200 words.
"""
            },
            {
                "chapter": "CHAPTER FIVE: SUMMARY, CONCLUSIONS AND RECOMMENDATIONS",
                "order": 5,
                "guidelines": """
Generate Chapter Five following AAMUSTED ITPDLL guidelines:

Structure:
5.0 Introduction
5.1 Summary of the Study
5.2 Summary of Key Findings
5.3 Conclusions
5.4 Recommendations
5.5 Suggestions for Further Research

Requirements:
- 10% of main text (approximately 1,200-1,300 words)
- Concise summary of entire study
- Clear conclusions based on findings
- Practical recommendations for stakeholders
- Recommendations should be specific and actionable
- Suggestions for future research
- No new information or literature

Aim for approximately 5 pages for this chapter.
VERY IMPORTANT: Keep the total word count between 1,200 to 1,300 words.
"""
            },
            {
                "chapter": "REFERENCES",
                "order": 6,
                "guidelines": """
Generate a comprehensive reference list following APA 7th edition format.

Requirements:
- Include all sources cited in the text
- Use APA 7th edition format consistently
- Alphabetical order by author surname
- Mix of books, journal articles, reports, and online sources
- Emphasis on recent sources (2010-2024)
- Include Ghanaian sources where relevant
- Minimum 30-40 references for undergraduate project
- Ensure all in-text citations have corresponding references
"""
            },
            {
                "chapter": "APPENDICES",
                "order": 7,
                "guidelines": """
Generate comprehensive appendices for the project:

Include:
- Appendix A: Research Instruments (questionnaires, interview guides)
- Appendix B: Sample Data/Raw Data
- Appendix C: Additional Tables/Figures
- Appendix D: Letters of Introduction/Consent Forms
- Appendix E: Any other relevant materials

Requirements:
- Professional formatting
- Complete and detailed instruments
- Realistic sample data
- Proper labeling and organization
- Support the methodology chapter
"""
            },
            {
                "chapter": "ABSTRACT",
                "order": 0,
                "guidelines": """
Generate a comprehensive abstract following AAMUSTED guidelines:

Structure:
- Purpose of the research
- Methodology used
- Key findings/results
- Conclusions and/or recommendations

Requirements:
- Maximum one page (250-300 words)
- Self-contained summary
- No references or citations
- Written in past tense
- Clear and concise
- Reflects the entire study
"""
            }
        ]

        # Generate chapters
        total_chapters = len(chapters_data)
        completed_chapters = 0

        logger.info(f"Starting generation of {total_chapters} chapters for project {project_id}")

        for i, chapter_info in enumerate(chapters_data, 1):
            chapter_name = chapter_info["chapter"]
            chapter_order = chapter_info["order"]
            guidelines = chapter_info["guidelines"]

            logger.info(f"Generating chapter {i}/{total_chapters}: {chapter_name}")

            # Store chapter as generating first
            if not store_project_chapter(project_id, chapter_name, "", chapter_order, 'generating'):
                logger.error(f"Failed to create database record for chapter: {chapter_name}")
                continue

            # Generate chapter content with full context
            full_prompt = f"""
PROJECT CONTEXT:
- Student: {project.student_name}
- School: {project.school}
- Subject: {project.subject}
- Topic: {project.topic}
- Degree Type: {project.degree_type}
- Research Type: {project.research_type}
- Supervisor: {project.supervisor_name}

{chapter_name}

{guidelines}
"""
            chapter_content = generate_chapter(chat_session, chapter_name, full_prompt, project_id, session_id)

            if chapter_content:
                # Update chapter with completed content
                chapter = ProjectChapter.query.filter_by(
                    project_id=project_id,
                    chapter_name=chapter_name
                ).first()

                if chapter:
                    chapter.chapter_content = chapter_content
                    chapter.status = 'completed'
                    chapter.generated_at = datetime.utcnow()
                    chapter.calculate_word_count()
                    db.session.commit()
                    completed_chapters += 1
                    logger.info(f"Successfully generated chapter: {chapter_name}")
                else:
                    logger.error(f"Could not find chapter record for: {chapter_name}")
            else:
                # Update chapter with error status
                chapter = ProjectChapter.query.filter_by(
                    project_id=project_id,
                    chapter_name=chapter_name
                ).first()

                if chapter:
                    chapter.chapter_content = "Error generating chapter content."
                    chapter.status = 'error'
                    db.session.commit()

                logger.error(f"Failed to generate chapter: {chapter_name}")

            # Update project progress
            progress = int((completed_chapters / total_chapters) * 100)
            project.progress = progress
            db.session.commit()

            logger.info(f"Project {project_id} progress: {progress}% ({completed_chapters}/{total_chapters} chapters completed)")

        # Update project status
        end_time = time.time()
        total_time = end_time - start_time

        if completed_chapters == total_chapters:
            project.status = 'completed'
            project.completed_at = datetime.utcnow()
            project.progress = 100
            logger.info(f"✅ Project {project_id} completed successfully in {total_time:.2f}s ({completed_chapters}/{total_chapters} chapters)")
        else:
            project.status = 'error'
            project.progress = int((completed_chapters / total_chapters) * 100)
            logger.error(f"❌ Project {project_id} completed with errors in {total_time:.2f}s ({completed_chapters}/{total_chapters} chapters)")

        db.session.commit()
        return completed_chapters == total_chapters

    except Exception as e:
        end_time = time.time()
        total_time = end_time - start_time
        logger.error(f"Critical error generating project content for project {project_id} after {total_time:.2f}s: {e}")

        # Log full traceback for debugging
        import traceback
        logger.error(f"Full traceback: {traceback.format_exc()}")

        # Update project status to error
        try:
            project = Project.query.get(project_id)
            if project:
                project.status = 'error'
                project.progress = 0
                db.session.commit()
                logger.info(f"Updated project {project_id} status to 'error'")
        except Exception as db_error:
            logger.error(f"Failed to update project status after error: {db_error}")

        return False

def process_project_correction(correction_id):
    """Process a correction request for a project"""
    try:
        from .models import ProjectCorrection

        logger.info(f"Starting correction processing for correction ID: {correction_id}")

        # Get the correction request
        correction = ProjectCorrection.query.get(correction_id)
        if not correction:
            logger.error(f"Correction {correction_id} not found")
            return False

        # Get the associated project
        project = correction.project
        if not project:
            logger.error(f"Project not found for correction {correction_id}")
            return False

        # Update correction status to processing
        correction.status = 'processing'
        project.status = 'correcting'
        db.session.commit()

        # Configure AI
        configure_genai()
        model = genai.GenerativeModel('gemini-2.5-pro')

        # Determine if correction is for specific chapter or entire project
        if correction.target_chapter and correction.target_chapter != "":
            # Apply correction to specific chapter
            success = apply_correction_to_chapter(correction, model)
        else:
            # Apply correction to entire project
            success = apply_correction_to_project(correction, model)

        if success:
            correction.status = 'completed'
            correction.processed_at = datetime.utcnow()
            project.status = 'completed'
            logger.info(f"✅ Correction {correction_id} processed successfully")
        else:
            correction.status = 'failed'
            correction.correction_notes = "Failed to process correction. Please try again."
            project.status = 'completed'  # Revert to completed status
            logger.error(f"❌ Correction {correction_id} processing failed")

        db.session.commit()
        return success

    except Exception as e:
        logger.error(f"Error processing correction {correction_id}: {e}")

        # Update status to failed
        try:
            correction = ProjectCorrection.query.get(correction_id)
            if correction:
                correction.status = 'failed'
                correction.correction_notes = f"Processing error: {str(e)}"
                correction.project.status = 'completed'
                db.session.commit()
        except Exception as db_error:
            logger.error(f"Failed to update correction status: {db_error}")

        return False

def apply_correction_to_chapter(correction, model):
    """Apply correction to a specific chapter"""
    try:
        project = correction.project
        target_chapter = correction.target_chapter

        # Create chapter name mapping for better matching
        chapter_mapping = {
            'introduction': ['INTRODUCTION', 'CHAPTER ONE'],
            'literature_review': ['LITERATURE REVIEW', 'CHAPTER TWO'],
            'methodology': ['RESEARCH METHODS', 'METHODOLOGY', 'CHAPTER THREE'],
            'data_analysis': ['RESULTS', 'DATA ANALYSIS', 'CHAPTER FOUR'],
            'results': ['RESULTS AND DISCUSSION', 'FINDINGS', 'CHAPTER FOUR'],
            'conclusion': ['CONCLUSIONS', 'SUMMARY', 'RECOMMENDATIONS', 'CHAPTER FIVE'],
            'references': ['REFERENCES', 'BIBLIOGRAPHY'],
            'appendices': ['APPENDICES', 'APPENDIX']
        }

        # Find the specific chapter
        chapter = None

        # First, try exact match
        chapter = ProjectChapter.query.filter_by(
            project_id=project.id,
            chapter_name=target_chapter
        ).first()

        if not chapter:
            # Try to find using mapping
            chapters = ProjectChapter.query.filter_by(project_id=project.id).all()

            # Check if target_chapter matches any mapping key
            if target_chapter.lower() in chapter_mapping:
                search_terms = chapter_mapping[target_chapter.lower()]
                for ch in chapters:
                    for term in search_terms:
                        if term.upper() in ch.chapter_name.upper():
                            chapter = ch
                            break
                    if chapter:
                        break

            # If still not found, try partial match with original name
            if not chapter:
                for ch in chapters:
                    if target_chapter.lower() in ch.chapter_name.lower():
                        chapter = ch
                        break

        if not chapter:
            logger.error(f"Chapter '{target_chapter}' not found for project {project.id}")
            correction.correction_notes = f"Chapter '{target_chapter}' not found. Available chapters: {[ch.chapter_name for ch in ProjectChapter.query.filter_by(project_id=project.id).all()]}"
            return False

        logger.info(f"Applying correction to chapter: {chapter.chapter_name}")

        # Create correction prompt
        correction_prompt = f"""
CORRECTION REQUEST FOR ACADEMIC PROJECT CHAPTER

PROJECT DETAILS:
- Student: {project.student_name}
- Subject: {project.subject}
- Topic: {project.topic}
- Degree: {project.degree_type}
- Research Type: {project.research_type}

CHAPTER TO CORRECT: {chapter.chapter_name}

CURRENT CHAPTER CONTENT:
{chapter.chapter_content}

CORRECTION FEEDBACK:
{correction.feedback_text}

CORRECTION TYPE: {correction.correction_type}

INSTRUCTIONS:
Please provide an improved version of this chapter that addresses the feedback above.
Maintain the academic tone, proper formatting, and ensure all corrections are applied.
Keep the same general structure but improve the content based on the feedback.

IMPROVED CHAPTER:
"""

        # Generate corrected content with retry logic
        chat_session = model.start_chat(history=[])
        response = None
        max_retries = 3

        for attempt in range(max_retries):
            try:
                if attempt > 0:
                    delay = min(2 ** attempt + random.uniform(0, 1), 60)
                    logger.info(f"Waiting {delay:.1f}s before retry...")
                    time.sleep(delay)

                response = chat_session.send_message(correction_prompt)
                break

            except Exception as e:
                if "429" in str(e) or "quota" in str(e).lower() or "rate" in str(e).lower():
                    logger.warning(f"Rate limit hit during correction (attempt {attempt + 1}): {e}")
                    if attempt < max_retries - 1:
                        retry_delay = 60
                        if "retry_delay" in str(e):
                            try:
                                import re
                                delay_match = re.search(r'seconds: (\d+)', str(e))
                                if delay_match:
                                    retry_delay = int(delay_match.group(1)) + 5
                            except:
                                pass

                        logger.info(f"Waiting {retry_delay}s before retry...")
                        time.sleep(retry_delay)
                        continue
                    else:
                        correction.correction_notes = f"Rate limit exceeded. Please try again later. Your free tier allows 50 requests per day."
                        return False
                else:
                    logger.error(f"API error during correction (attempt {attempt + 1}): {e}")
                    if attempt == max_retries - 1:
                        correction.correction_notes = f"API error: {str(e)}"
                        return False
                    continue

        if response and response.text:
            # Store the original content as backup
            original_content = chapter.chapter_content

            # Update chapter with corrected content
            chapter.chapter_content = response.text
            chapter.updated_at = datetime.utcnow()
            chapter.calculate_word_count()

            # Store correction details
            correction.corrected_content = response.text
            correction.correction_notes = f"Successfully corrected chapter '{chapter.chapter_name}'. Original content backed up."

            db.session.commit()
            logger.info(f"Successfully applied correction to chapter: {chapter.chapter_name}")
            return True
        else:
            logger.error(f"Failed to generate corrected content for chapter: {chapter.chapter_name}")
            correction.correction_notes = "Failed to generate corrected content"
            return False

    except Exception as e:
        logger.error(f"Error applying correction to chapter: {e}")
        correction.correction_notes = f"Error applying correction: {str(e)}"
        return False

def apply_correction_to_project(correction, model):
    """Apply correction to the entire project"""
    try:
        project = correction.project
        chapters = project.get_generated_chapters()

        logger.info(f"Applying correction to entire project: {project.topic}")

        corrected_chapters = 0

        for chapter in chapters:
            if not chapter.chapter_content:
                continue

            # Create chapter-specific correction prompt
            correction_prompt = f"""
CORRECTION REQUEST FOR ACADEMIC PROJECT CHAPTER

PROJECT DETAILS:
- Student: {project.student_name}
- Subject: {project.subject}
- Topic: {project.topic}
- Degree: {project.degree_type}
- Research Type: {project.research_type}

CHAPTER: {chapter.chapter_name}

CURRENT CONTENT:
{chapter.chapter_content}

GENERAL PROJECT FEEDBACK:
{correction.feedback_text}

CORRECTION TYPE: {correction.correction_type}

INSTRUCTIONS:
Please improve this chapter based on the general feedback provided.
Apply the feedback where relevant to this specific chapter.
Maintain academic standards, proper formatting, and coherent flow.
If the feedback doesn't apply to this chapter, make minimal improvements to grammar and clarity.

IMPROVED CHAPTER:
"""

            try:
                # Generate corrected content for this chapter with retry logic
                chat_session = model.start_chat(history=[])
                response = None
                max_retries = 3

                for attempt in range(max_retries):
                    try:
                        # Add delay between chapters to prevent rate limiting
                        if corrected_chapters > 0 or attempt > 0:
                            delay = 2 + random.uniform(0, 1)  # Base delay plus jitter
                            time.sleep(delay)

                        response = chat_session.send_message(correction_prompt)
                        break

                    except Exception as api_error:
                        if "429" in str(api_error) or "quota" in str(api_error).lower() or "rate" in str(api_error).lower():
                            logger.warning(f"Rate limit hit for chapter {chapter.chapter_name} (attempt {attempt + 1})")
                            if attempt < max_retries - 1:
                                retry_delay = 60
                                if "retry_delay" in str(api_error):
                                    try:
                                        import re
                                        delay_match = re.search(r'seconds: (\d+)', str(api_error))
                                        if delay_match:
                                            retry_delay = int(delay_match.group(1)) + 5
                                    except:
                                        pass

                                logger.info(f"Waiting {retry_delay}s before retry...")
                                time.sleep(retry_delay)
                                continue
                            else:
                                logger.error(f"Rate limit exceeded for chapter {chapter.chapter_name}. Skipping.")
                                break
                        else:
                            logger.error(f"API error for chapter {chapter.chapter_name} (attempt {attempt + 1}): {api_error}")
                            if attempt == max_retries - 1:
                                break
                            continue

                if response and response.text:
                    # Update chapter with corrected content
                    chapter.chapter_content = response.text
                    chapter.updated_at = datetime.utcnow()
                    chapter.calculate_word_count()
                    corrected_chapters += 1
                    logger.info(f"Corrected chapter: {chapter.chapter_name}")

                    # Add delay to avoid rate limiting
                    time.sleep(2 + random.uniform(0, 1))
                else:
                    logger.warning(f"Failed to correct chapter: {chapter.chapter_name}")

            except Exception as chapter_error:
                logger.error(f"Error correcting chapter {chapter.chapter_name}: {chapter_error}")
                continue

        # Update correction details
        if corrected_chapters == 0:
            correction.correction_notes = f"No chapters were corrected. This may be due to rate limiting. Please try again later."
        elif corrected_chapters < len(chapters):
            correction.correction_notes = f"Applied corrections to {corrected_chapters} out of {len(chapters)} chapters. Some chapters may have been skipped due to rate limiting."
        else:
            correction.correction_notes = f"Successfully applied corrections to all {corrected_chapters} chapters"

        if corrected_chapters > 0:
            db.session.commit()
            logger.info(f"Successfully applied corrections to {corrected_chapters} chapters")
            return True
        else:
            logger.error("Failed to correct any chapters")
            correction.correction_notes += " If this persists, you may have exceeded your daily API quota. Please try again tomorrow or consider upgrading your API plan."
            return False

    except Exception as e:
        logger.error(f"Error applying correction to project: {e}")
        correction.correction_notes = f"Error applying project correction: {str(e)}"
        return False

def create_word_document(project):
    """Create a Word document from project data"""
    try:
        doc = Document()

        # Set document styles
        style = doc.styles['Normal']
        style.font.name = 'Times New Roman'

        # Title Page
        title_paragraph = doc.add_paragraph()
        title_paragraph.alignment = 1  # Center alignment

        title_run = title_paragraph.add_run("AKENTEN APPIAH-MENKA UNIVERSITY OF SKILLS TRAINING AND\nENTREPRENEURIAL DEVELOPMENT\n\n")
        title_run.bold = True

        title_run2 = title_paragraph.add_run("INSTITUTE FOR TEACHER PROFESSIONAL DEVELOPMENT AND LIFELONG LEARNING (ITPDLL)\n\n")
        title_run2.bold = True

        title_run3 = title_paragraph.add_run(f"{project.topic.upper()}\n\n")
        title_run3.bold = True

        title_run4 = title_paragraph.add_run(f"BY\n{project.student_name.upper()}\n\n")
        title_run4.bold = True

        degree_text = f"A Project work Submitted to the Institute for Teacher Professional Development and Lifelong Learning in Partial Fulfilment of the Requirements for the Award of {project.degree_type} Degree in the Akenten Appiah-Menka University of Skills Training and Entrepreneurial Development.\n\n"
        title_paragraph.add_run(degree_text)

        month_year = datetime.now().strftime("%B %Y").upper()
        title_paragraph.add_run(month_year)

        doc.add_page_break()

        # Add chapters in order
        chapters = project.get_generated_chapters()
        for chapter in chapters:
            if chapter.chapter_content:
                # Add chapter heading
                heading = doc.add_heading(chapter.chapter_name, level=1)
                heading.alignment = 1  # Center alignment

                # Add chapter content
                paragraphs = chapter.chapter_content.split('\n\n')
                for paragraph in paragraphs:
                    if paragraph.strip():
                        doc.add_paragraph(paragraph.strip())

                doc.add_page_break()

        return doc

    except Exception as e:
        logger.error(f"Error creating Word document for project {project.id}: {e}")
        raise

def generate_unique_key(project_info):
    """Generate a unique key for the project"""
    data = f"{project_info['topic']}{project_info['student_name']}{project_info['school']}"
    return hashlib.md5(data.encode()).hexdigest()[:8]
