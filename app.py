from flask import Flask, render_template, request, jsonify, redirect, url_for
import mysql.connector
from db_config import db_config
import datetime
import re

# ==========================================
# 1. INITIALIZE THE APP (This was missing!)
# ==========================================
app = Flask(__name__)

# --- Database Helper ---
def get_db_connection():
    try:
        conn = mysql.connector.connect(**db_config)
        return conn
    except mysql.connector.Error as err:
        print(f"Error connecting to DB: {err}")
        return None

# --- Logic Functions ---
def compute_recommendations(expdate, dose, dailydose, noof, storage_field):
    recs = []
    fmt_candidates = ["%d-%m-%Y", "%d-%m-%y", "%d/%m/%Y", "%Y-%m-%d"]
    exp_date_obj = None
    for fmt in fmt_candidates:
        try:
            exp_date_obj = datetime.datetime.strptime(str(expdate), fmt).date()
            break
        except:
            continue
    
    if exp_date_obj:
        days_left = (exp_date_obj - datetime.date.today()).days
        if days_left < 0: recs.append("Medicine EXPIRED - do NOT use.")
        else: recs.append(f"Expiry OK ({days_left} days left).")
    else:
        recs.append("Expiry: date format unknown.")

    if storage_field and "fridge" in storage_field.lower():
        recs.append("Keep refrigerated.")
    else:
        recs.append("Store in a cool, dry place.")
    return recs

def parse_intent(text, context_ref=None):
    t = text.lower().strip()
    m = re.search(r"(ref[-_0-9a-zA-Z]+|\bref\s*\d+|\bpt[-_0-9a-zA-Z]+)", t)
    ref = None
    if m:
        ref = re.sub(r"(reference|patient)\s*[:#]?\s*", "", m.group(0)).replace(" ", "")
    elif re.fullmatch(r"\d{3,}", t):
        ref = t
    
    if not ref and context_ref:
        ref = context_ref

    if any(k in t for k in ["show", "details", "display", "find"]) and ref: return "show_patient", ref
    if any(k in t for k in ["recommend", "advice", "suggest"]) and ref: return "recommend", ref
    if any(k in t for k in ["how many", "supply", "days left"]) and ref: return "supply", ref
    if any(s in t for s in ["fever", "cough", "pain", "headache"]): return "symptom", None
    
    if ref: return "show_patient", ref
    return "unknown", ref

# ==========================================
# 2. APP ROUTES
# ==========================================

@app.route('/')
def index():
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM hospital")
        patients = cursor.fetchall()
        conn.close()
        return render_template('index.html', patients=patients)
    else:
        return "Database Connection Failed. Check Terminal."

@app.route('/add', methods=['POST'])
def add_patient():
    data = request.form
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        sql = """INSERT INTO hospital (Nameoftablets, Reference_No, dose, Numbersoftablets, lot, issuedate, expdate, dailydose, storage, nhsnumber, patientname, DOB, patientaddress) 
                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""
        val = (data['name'], data['ref'], data['dose'], data['no_of_tablets'], data['lot'], data['issue_date'], 
               data['exp_date'], data['daily_dose'], data['storage'], data['nhs'], data['pname'], data['dob'], data['address'])
        cur.execute(sql, val)
        conn.commit()
        conn.close()
    except Exception as e:
        print("Error adding:", e)
    return redirect(url_for('index'))

@app.route('/update', methods=['POST'])
def update_patient():
    data = request.form
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        sql = """UPDATE hospital SET Nameoftablets=%s, dose=%s, Numbersoftablets=%s, lot=%s, issuedate=%s, expdate=%s, 
                 dailydose=%s, storage=%s, nhsnumber=%s, patientname=%s, DOB=%s, patientaddress=%s 
                 WHERE Reference_No=%s"""
        val = (data['name'], data['dose'], data['no_of_tablets'], data['lot'], data['issue_date'], 
               data['exp_date'], data['daily_dose'], data['storage'], data['nhs'], data['pname'], 
               data['dob'], data['address'], data['ref'])
        cur.execute(sql, val)
        conn.commit()
        conn.close()
    except Exception as e:
        print("Error updating:", e)
    return redirect(url_for('index'))

@app.route('/delete/<ref>', methods=['GET'])
def delete_patient(ref):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM hospital WHERE Reference_No=%s", (ref,))
        conn.commit()
        conn.close()
    except Exception as e:
        print("Error deleting:", e)
    return redirect(url_for('index'))

# --- FIXED CHAT ROUTE (With Error Handling) ---
@app.route('/chat', methods=['POST'])
def chat():
    try:
        req = request.json
        user_text = req.get('message', '')
        context_ref = req.get('context_ref', '')

        print(f"User sent: {user_text} | Context: {context_ref}") # Debug print

        intent, ref = parse_intent(user_text, context_ref)
        print(f"Detected Intent: {intent} | Ref: {ref}") # Debug print
        
        response_text = "I didn't understand. Try 'show ref123' or select a patient."
        
        if intent in ["show_patient", "recommend", "supply"] and ref:
            conn = get_db_connection()
            cur = conn.cursor(dictionary=True) 
            cur.execute("SELECT * FROM hospital WHERE Reference_No=%s", (ref,))
            row = cur.fetchone()
            conn.close()
            
            if row:
                if intent == "show_patient":
                    # Note: Ensure these keys match your DB column names exactly
                    response_text = f"Patient: {row['patientname']} <br> Tablet: {row['Nameoftablets']} <br> Dose: {row['dose']}"
                
                elif intent == "recommend":
                    recs = compute_recommendations(row['expdate'], row['dose'], row['dailydose'], row['Numbersoftablets'], row['storage'])
                    response_text = "<b>Recommendations:</b><br>" + "<br>".join(recs)
                
                elif intent == "supply":
                    try:
                        num = float(row['Numbersoftablets']) if row['Numbersoftablets'] else 0
                        daily = float(row['dailydose']) if row['dailydose'] else 0
                        if daily > 0:
                            days = int(num / daily)
                            response_text = f"Estimated supply: {days} days remaining."
                        else:
                            response_text = "Daily dose is zero, cannot calculate supply."
                    except Exception as e:
                        print(f"Math Error: {e}")
                        response_text = "Could not calculate supply (check data)."
            else:
                response_text = f"No record found for Reference: {ref}"
                
        elif intent == "symptom":
            if "fever" in user_text: response_text = "For fever: Rest and hydration. Consult doctor if high."
            elif "cough" in user_text: response_text = "For cough: Warm water and steam."
            else: response_text = "Please consult a doctor for these symptoms."

        return jsonify({"response": response_text})

    except Exception as e:
        print("CRITICAL ERROR IN CHAT:", e) 
        return jsonify({"response": f"System Error: {str(e)}"}), 500

if __name__ == '__main__':
    app.run(debug=True)