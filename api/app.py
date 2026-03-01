from flask import Flask, render_template, request, jsonify, Response, session
from flask_cors import CORS
import os
import pandas as pd
import time
from datetime import timedelta

from chatbot_api import ChatbotAPI   # make sure this path is correct


# --------------------------------
# APP SETUP
# --------------------------------

app = Flask(__name__)
app.secret_key = os.urandom(24)  # For session management
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=1)

CORS(
    app,
    origins=["http://localhost:8080"],
    supports_credentials=True,
    allow_headers=["Content-Type", "Session-ID"],
    methods=["GET", "POST", "OPTIONS"]
)

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


# Dictionary to store chatbot instances per session
chatbot_sessions = {}


def get_or_create_chatbot(session_id: str = None) -> ChatbotAPI:
    """Get existing chatbot for session or create new one."""
    if session_id is None:
        session_id = request.headers.get('Session-ID') or session.get('session_id')
    
    if not session_id:
        import uuid
        session_id = str(uuid.uuid4())
        session['session_id'] = session_id
    
    if session_id not in chatbot_sessions:
        chatbot_sessions[session_id] = ChatbotAPI(session_id=session_id)
    
    return chatbot_sessions[session_id]


# --------------------------------
# CSV CLEANING FUNCTION
# --------------------------------

def clean_csv(file_path: str) -> str:
    """
    Advanced CSV cleaner:
    - Handles broken quotes/newlines
    - Preserves text columns
    - Normalizes headers
    - Rebuilds safe CSV
    """

    print("Reading CSV in tolerant mode...")

    # STEP 1: Tolerant read
    df = pd.read_csv(
        file_path,
        engine="python",
        sep=",",
        quotechar='"',
        escapechar="\\",
        encoding="utf-8",
        on_bad_lines="warn"
    )

    print("Loaded rows:", len(df))

    # STEP 2: Drop empty columns
    df = df.dropna(axis=1, how="all")

    # STEP 3: Drop mostly empty columns (95%)
    threshold = len(df) * 0.05
    df = df.dropna(axis=1, thresh=threshold)

    # STEP 4: Normalize headers
    new_columns = []

    for i, col in enumerate(df.columns):

        col = str(col).strip()

        if not col or col.lower().startswith("unnamed"):
            name = f"column_{i+1}"
        else:
            name = (
                col.lower()
                .replace(" ", "_")
                .replace("-", "_")
                .replace(".", "")
            )

        new_columns.append(name)

    df.columns = new_columns

    # STEP 5: Clean text columns
    for col in df.columns:
        if df[col].dtype == "object":

            df[col] = (
                df[col]
                .astype(str)
                .str.replace("\n", " ", regex=False)
                .str.replace("\r", " ", regex=False)
                .str.replace("\t", " ", regex=False)
                .str.strip()
            )

    # STEP 6: Export safe CSV
    clean_path = file_path.replace(".csv", "_cleaned.csv")

    df.to_csv(
        clean_path,
        index=False,
        encoding="utf-8",
        quoting=1,      # Quote all text
        escapechar="\\"
    )

    print("Saved:", clean_path)

    return clean_path


# --------------------------------
# ROUTES
# --------------------------------

@app.route("/")
def home():
    return render_template("index.html")


# --------------------------------
# FILE UPLOAD
# --------------------------------

@app.route("/upload", methods=["POST"])
def upload_file():
    try:
        if "file" not in request.files:
            return jsonify({"success": False, "error": "No file uploaded"})

        file = request.files["file"]

        if file.filename == "":
            return jsonify({"success": False, "error": "No file selected"})

        # Get or create chatbot for this session
        chatbot = get_or_create_chatbot()
        session_id = chatbot.session_id

        filename = file.filename.lower()
        # Create session-specific upload folder
        session_upload_folder = os.path.join(app.config["UPLOAD_FOLDER"], session_id)
        os.makedirs(session_upload_folder, exist_ok=True)
        filepath = os.path.join(session_upload_folder, file.filename)

        file.save(filepath)

        if filename.endswith(".csv"):
            cleaned_path = clean_csv(filepath)
            result = chatbot.load_file(cleaned_path)
        else:
            result = chatbot.load_file(filepath)

        response_data = result.to_dict()
        response_data['session_id'] = session_id
        return jsonify(response_data)

    except Exception as e:
        print(f"Upload error: {str(e)}")
        return jsonify({
            "success": False,
            "error": "Unable to upload file. Please try again with a valid CSV or Excel file."
        })


# --------------------------------
# NORMAL ASK (FULL RESPONSE)
# --------------------------------

@app.route("/ask", methods=["POST"])
def ask():
    try:
        data = request.get_json()
        question = data.get("question", "").strip()

        if not question:
            return jsonify({"success": False, "error": "Please enter a question."})

        # Get chatbot for this session
        chatbot = get_or_create_chatbot()

        # Format with Markdown instructions
        formatted = (
            question
            + "\n\nFormat your answer using Markdown with headings, bullet points, bold text, and tables where appropriate. Provide specific numbers and real data from the analysis, not generic statements."
        )

        result = chatbot.ask(formatted)
        return jsonify(result.to_dict())

    except Exception as e:
        print(f"Ask error: {str(e)}")
        return jsonify({
            "success": False,
            "error": "I'm having trouble processing your question. Please try rephrasing it or ask something else."
        })


# --------------------------------
# STREAMING ASK (CHATGPT STYLE)
# --------------------------------

@app.route("/ask_stream", methods=["POST"])
def ask_stream():
    try:
        data = request.get_json()
        question = data.get("question", "").strip()

        if not question:
            return jsonify({"success": False, "error": "Please enter a question."})

        # Get chatbot for this session
        chatbot = get_or_create_chatbot()

        formatted = (
            question
            + "\n\nFormat your answer in Markdown using headings, bullet points, and tables. Provide specific numbers and real data."
        )

        def generate():
            try:
                # Get full response first
                result = chatbot.ask(formatted)

                # Adjust if your API differs
                text = result.text if hasattr(result, "text") else result.to_dict().get("data", {}).get("answer", "")

                words = text.split(" ")

                for word in words:
                    yield f"data: {word}\n\n"
                    time.sleep(0.05)  # typing speed

                yield "data: [DONE]\n\n"

            except Exception as e:
                print(f"Stream error: {str(e)}")
                yield f"data: I'm having trouble answering that question. Please try rephrasing.\n\n"
                yield "data: [DONE]\n\n"

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no"  # Disable buffering (NGINX)
            }
        )
    except Exception as e:
        print(f"Stream setup error: {str(e)}")
        return jsonify({"success": False, "error": "Unable to process streaming request."})


# --------------------------------
# SCHEMA
# --------------------------------

@app.route("/schema")
def schema():
    try:
        chatbot = get_or_create_chatbot()
        result = chatbot.get_schema()
        return jsonify(result.to_dict())

    except Exception as e:
        print(f"Schema error: {str(e)}")
        return jsonify({
            "success": False,
            "error": "Unable to retrieve schema information. Please make sure a file is loaded."
        })


# --------------------------------
# RUN SERVER
# --------------------------------

if __name__ == "__main__":

    # Disable reloader (fix DB lock issues)
    app.run(
        debug=True,
        use_reloader=False,
        threaded=True
    )
