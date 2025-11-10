import sqlite3
import json
from flask import Flask, jsonify
from flask_cors import CORS

app = Flask(__name__)
# Enable CORS to allow your HTML file to fetch data
CORS(app) 

DB_NAME = "notices.db"

def get_db_connection():
    """Connects to the SQLite database."""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row # This makes rows behave like dicts
    return conn

@app.route('/api/notices', methods=['GET'])
def get_notices():
    """API endpoint to get all notices from the database."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM notices ORDER BY last_updated DESC")
        rows = cursor.fetchall()
        conn.close()
        
        # Convert rows to a list of dicts
        notices = [dict(row) for row in rows]
        
        # Parse the JSON string 'keywords' back into a list
        for notice in notices:
            if notice.get('keywords'):
                notice['keywords'] = json.loads(notice['keywords'])
        
        return jsonify(notices)
    except Exception as e:
        print(f"Error fetching notices: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    print("Starting Flask server at http://127.0.0.1:5000")
    print("Go to your university_portal.html file to view the app.")
    app.run(port=5000, debug=True)