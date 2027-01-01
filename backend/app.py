import json

from datetime import date, datetime

from flask import Flask, request, jsonify
from flask_cors import CORS

from pypdf import PdfReader
import openpyxl

from .agent import InterviewAgent

from .config import (
    GEMINI_API_KEY,
    EXCEL_FILE_PATH,
    HISTORY_FILE_PATH,
    FRONTEND_ORIGINS,
    MAX_RESUME_SIZE_BYTES
)

from .services.resume_parser import (
    extract_resume_text,
    ResumeParsingError
)


# ==========================================
# FLASK APPLICATION INITIALIZATION
# ==========================================

app = Flask(__name__)

# ==========================================
# MAXIMUM REQUEST SIZE CONFIGURATION
# ==========================================

# Allow 64 KB of multipart-form overhead
# in addition to the maximum 5 MB resume.
app.config["MAX_CONTENT_LENGTH"] = (
    MAX_RESUME_SIZE_BYTES + (64 * 1024)
)


# CORS configuration
# We will restrict allowed origins in a later security step.
# ==========================================
# CORS CONFIGURATION
# ==========================================

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": FRONTEND_ORIGINS
        }
    }
)


# ==========================================
# AI AGENT INITIALIZATION
# ==========================================

interviewer = InterviewAgent(GEMINI_API_KEY)



# ==========================================
# STANDARD API RESPONSE HELPERS
# ==========================================

def api_success(data=None, message="Request completed successfully", status_code=200):
    """
    Creates a standardized successful API response.
    """

    return jsonify({
        "success": True,
        "message": message,
        "data": data
    }), status_code


def api_error(message="Something went wrong", status_code=400):
    """
    Creates a standardized error API response.
    """

    return jsonify({
        "success": False,
        "message": message,
        "data": None
    }), status_code


# ==========================================
# LARGE REQUEST ERROR HANDLER
# ==========================================

@app.errorhandler(413)
def handle_request_too_large(error):

    return api_error(
        "Uploaded request exceeds the allowed size.",
        413
    )



# ==========================================
# REQUEST VALIDATION HELPERS
# ==========================================

def get_json_object():
    """
    Validates that the incoming request contains
    a valid JSON object.
    """

    # Check JSON Content-Type
    if not request.is_json:
        return None, api_error(
            "Content-Type must be application/json.",
            415
        )

    # Safely parse JSON
    data = request.get_json(silent=True)

    # Validate JSON object
    if not isinstance(data, dict):
        return None, api_error(
            "Request body must be a valid JSON object.",
            400
        )

    return data, None


# ==========================================
# DATE OF BIRTH NORMALIZATION
# ==========================================

def normalize_excel_dob(value):
    """
    Converts Excel DOB values into a standard date object.

    Supports:
    1. Excel datetime values
    2. Python date values
    3. DD/MM/YYYY string values
    4. DDMMYYYY string values
    5. YYYY-MM-DD string values

    Returns:
        date object if valid, otherwise None.
    """

    # Case 1: Excel stores DOB as datetime
    if isinstance(value, datetime):
        return value.date()

    # Case 2: Value is already a date
    if isinstance(value, date):
        return value

    # Case 3: DOB is stored as text
    if isinstance(value, str):

        value = value.strip()

        supported_formats = [
            "%d/%m/%Y",
            "%d%m%Y",
            "%Y-%m-%d"
        ]

        for date_format in supported_formats:
            try:
                return datetime.strptime(
                    value,
                    date_format
                ).date()

            except ValueError:
                continue

    # Invalid or unsupported DOB
    return None



# --- 🛠️ DATABASE HELPERS ---
def load_db():
    """Reads the JSON database and returns a dictionary of users."""
    if not HISTORY_FILE_PATH.exists():
        return {}
    try:
        with open(HISTORY_FILE_PATH, 'r', encoding='utf-8') as f:
            content = f.read()
            if not content.strip():
                return {}
            return json.loads(content)
    except Exception as e:
        print(f"⚠️ DB Load Error: {e}")
        return {}

def save_db(data):
    """Writes the dictionary back to the JSON file."""
    try:
        with open(HISTORY_FILE_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"⚠️ DB Save Error: {e}")

# Initialize file if missing
if not HISTORY_FILE_PATH.exists():
    save_db({})

# --- 📚 ROUTES ---

@app.route('/api/history', methods=['GET'])
def get_history():
    """Returns interview history SPECIFIC to the requested User ID."""
    user_id = request.args.get('userId')
    
    if not user_id:
        return jsonify([]) # No ID, no data
    
    db = load_db()
    # Return this specific user's list, or empty if new
    user_data = db.get(user_id, [])
    return jsonify(user_data)

@app.route('/api/clear-session', methods=['POST'])
def clear_session():
    """Clears interview history for a specific user."""

    # Step 1: Validate JSON request
    data, error_response = get_json_object()

    if error_response:
        return error_response

    # Step 2: Validate User ID
    user_id = data.get("userId")

    if not isinstance(user_id, str) or not user_id.strip():
        return api_error(
            "A valid userId is required.",
            400
        )

    user_id = user_id.strip()

    # Step 3: Load interview history
    db = load_db()

    # Step 4: Check whether interview history exists
    if user_id not in db:
        return api_error(
            "No interview history found for this user.",
            404
        )

    # Step 5: Clear interview history
    db[user_id] = []

    save_db(db)

    # Step 6: Return standardized success response
    return api_success(
        data={"status": "cleared"},
        message="Interview history cleared successfully.",
        status_code=200
    )

@app.route('/api/generate-questions', methods=['POST'])
def generate_questions():
    """Generates interview questions using the Agent."""
    data = request.json
    try:
        questions = interviewer.generate_interview(
            skills=data.get('skills', []),
            persona=data.get('persona', 'Formal')
        )
        return jsonify(questions)
    except Exception as e:
        print(f"Error generating questions: {e}")
        # Fallback question if AI fails
        return jsonify([{
            "question": "Describe a technical challenge you have faced.",
            "answer": "A detailed description of a problem and solution."
        }])

@app.route('/api/evaluate-answer', methods=['POST'])
def evaluate_answer():
    """Evaluates answer, handles skips, and saves to USER-SPECIFIC list."""
    data = request.json
    
    # 1. Get Data
    user_id = data.get('userId')
    question = data.get('question')
    user_answer = data.get('userAnswer')
    expected_answer = data.get('expectedAnswer', '') 

    if not user_id:
        print("❌ Error: Answer submitted without User ID")
        return jsonify("Error: Missing User ID"), 400

    clean_evaluation = ""

    # 2. Logic: Skip vs Evaluate
    if not user_answer or user_answer.strip().upper() == "SKIPPED":
        print(f"⏩ Question Skipped by {user_id}")
        user_answer = "SKIPPED"
        clean_evaluation = "Question skipped by candidate."
    else:
        # Call AI Agent
        try:
            raw_result = interviewer.evaluate_response(question, user_answer)
            if isinstance(raw_result, str):
                clean_evaluation = raw_result.replace("Neural Reference not available for this segment", "").strip()
                if not clean_evaluation: clean_evaluation = "Answer recorded."
            else:
                clean_evaluation = str(raw_result)
        except Exception as e:
            print(f"❌ AI Eval Error: {e}")
            clean_evaluation = "Evaluation unavailable."

    # 3. Save to User Database
    try:
        db = load_db()
        
        # Create user entry if it doesn't exist
        if user_id not in db:
            db[user_id] = []
            
        # Add new answer
        db[user_id].append({
            "question": question,
            "user_answer": user_answer,
            "expected_answer": expected_answer,
            "evaluation": clean_evaluation
        })

        save_db(db)
        print(f"✅ Saved entry for {user_id}. Total q's: {len(db[user_id])}")
            
    except Exception as e:
        print(f"⚠️ Save Error: {e}")

    return jsonify(clean_evaluation)


# ==========================================
# RESUME PARSING API
# ==========================================

@app.route('/api/parse-resume', methods=['POST'])
def parse_resume():
    """
    Uploads a resume, extracts its text,
    and analyzes the extracted information.
    """

    # Step 1: Check uploaded file
    if "resume" not in request.files:
        return api_error(
            "No resume file was uploaded.",
            400
        )

    uploaded_file = request.files["resume"]

    # Step 2: Extract resume text
    try:
        resume_text = extract_resume_text(uploaded_file)

    except ResumeParsingError as exc:
        return api_error(
            str(exc),
            exc.status_code
        )

    # Step 3: Analyze extracted resume text
    try:
        result = interviewer.parse_resume(resume_text)

        # Validate AI response structure
        if not isinstance(result, dict):
            app.logger.error(
                "Resume agent returned an invalid response."
            )

            return api_error(
                "Resume analysis returned an invalid response.",
                502
            )

        skills = result.get("skills")

        if not isinstance(skills, list):
            return api_error(
                "Resume analysis returned an invalid skills list.",
                502
            )

        # Do not report success without actual extracted skills
        if not skills:
            return api_error(
                "No technical skills could be identified "
                "from the uploaded resume.",
                422
            )

        # Step 4: Return standardized response
        return api_success(
            data=result,
            message="Resume analyzed successfully.",
            status_code=200
        )

    except Exception:
        app.logger.exception(
            "Resume analysis failed."
        )

        return api_error(
            "Resume analysis service is temporarily unavailable.",
            502
        )


# ==========================================
# USER LOGIN API
# ==========================================

@app.route('/api/login', methods=['POST'])
def login():
    """
    Authenticates a candidate using:
    1. Enrollment number
    2. Date of birth
    """

    # Step 1: Validate JSON request
    data, error_response = get_json_object()

    if error_response:
        return error_response

    # Step 2: Retrieve login credentials
    enrollment = data.get("enrollment")
    dob_input = data.get("dob")

    # Step 3: Validate enrollment number
    if not isinstance(enrollment, str) or not enrollment.strip():
        return api_error(
            "A valid enrollment number is required.",
            400
        )

    enrollment = enrollment.strip()

    # Step 4: Validate DOB input
    if not isinstance(dob_input, str) or not dob_input.strip():
        return api_error(
            "Date of birth is required.",
            400
        )

    dob_input = dob_input.strip()

    # Step 5: Validate DOB format
    if len(dob_input) != 8 or not dob_input.isascii() or not dob_input.isdigit():
        return api_error(
            "Date of birth must be in DDMMYYYY format.",
            400
        )

    # Step 6: Convert submitted DOB into date object
    try:
        submitted_dob = datetime.strptime(
            dob_input,
            "%d%m%Y"
        ).date()

    except ValueError:
        return api_error(
            "Please enter a valid date of birth.",
            400
        )

    workbook = None

    try:
        # Step 7: Load Excel workbook
        workbook = openpyxl.load_workbook(
            EXCEL_FILE_PATH,
            read_only=True,
            data_only=True
        )

        sheet = workbook.active

        # Step 8: Check registered candidates
        for row in sheet.iter_rows(
            min_row=2,
            values_only=True
        ):

            if len(row) < 2:
                continue

            stored_enrollment = row[0]
            stored_dob = row[1]

            if stored_enrollment is None or stored_dob is None:
                continue

            # Compare enrollment number
            if str(stored_enrollment).strip() != enrollment:
                continue

            # Normalize stored Excel DOB
            normalized_dob = normalize_excel_dob(
                stored_dob
            )

            # Compare enrollment and DOB
            if normalized_dob == submitted_dob:

                return api_success(
                    data={
                        "enrollment": enrollment
                    },
                    message="Login successful.",
                    status_code=200
                )

        # Step 9: Invalid credentials
        return api_error(
            "Invalid enrollment number or date of birth.",
            401
        )

    except Exception:
        app.logger.exception(
            "Login verification failed."
        )

        return api_error(
            "Unable to verify login at this time.",
            500
        )

    finally:
        if workbook is not None:
            workbook.close()

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)