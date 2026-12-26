import os
import json
from flask import Flask, request, jsonify
from flask_cors import CORS
from pypdf import PdfReader
import openpyxl
from agent import InterviewAgent 

from pathlib import Path
from dotenv import load_dotenv


# --- ENVIRONMENT CONFIGURATION ---

# Locate the main project directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load environment variables from the project root .env file
load_dotenv(PROJECT_ROOT / ".env")

app = Flask(__name__)
# Allow CORS for all domains to prevent blocking
CORS(app, resources={r"/api/*": {"origins": "*"}})

# --- GEMINI API CONFIGURATION ---

API_KEY = os.getenv("GEMINI_API_KEY")

if not API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. "
        "Please configure it in the project root .env file."
    )

# Initialize the Interview Agent
interviewer = InterviewAgent(API_KEY)

# --- 📂 FILE PATHS ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_FILE_PATH = os.path.join(BASE_DIR, "Users.xlsx")
# This JSON will now store data like: {"USER_123": [...], "USER_456": [...]}
HISTORY_FILE_PATH = os.path.join(BASE_DIR, "interview_history.json")

# --- 🛠️ DATABASE HELPERS ---
def load_db():
    """Reads the JSON database and returns a dictionary of users."""
    if not os.path.exists(HISTORY_FILE_PATH):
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
if not os.path.exists(HISTORY_FILE_PATH):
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
    """Wipes the history for a specific user to start a fresh interview."""
    data = request.json
    user_id = data.get('userId')
    
    if user_id:
        db = load_db()
        if user_id in db:
            db[user_id] = [] # Clear only this user's data
            save_db(db)
            print(f"🧹 Session cleared for user: {user_id}")
            return jsonify({"status": "cleared"}), 200
            
    return jsonify({"status": "error", "message": "No User ID provided"}), 400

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

@app.route('/api/parse-resume', methods=['POST'])
def parse_resume():
    """Extracts skills from PDF."""
    if 'resume' not in request.files: 
        return jsonify({"error": "No file uploaded"}), 400
    
    try:
        file = request.files['resume']
        reader = PdfReader(file)
        text = "".join([p.extract_text() for p in reader.pages if p.extract_text()])
        
        result = interviewer.parse_resume(text)
        return jsonify(result)

    except Exception as e:
        print(f"❌ Resume Error: {e}")
        return jsonify({"skills": ["General"], "experience_level": "Fresher"}), 200

@app.route('/api/login', methods=['POST'])
def login():
    """Login check against Excel."""
    data = request.json
    try:
        wb = openpyxl.load_workbook(EXCEL_FILE_PATH)
        sheet = wb.active
        for row in sheet.iter_rows(min_row=2, values_only=True):
            # Column 0 is Enrollment/User ID
            if str(row[0]).strip() == str(data.get('enrollment')).strip():
                return jsonify({"success": True}), 200
        return jsonify({"success": False}), 401
    except Exception as e: 
        print(f"Login Error: {e}")
        return jsonify({"success": False}), 500

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)