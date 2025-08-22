# app.py (Flask backend)
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, send_file
from flask_mysqldb import MySQL
from werkzeug.utils import secure_filename
from datetime import datetime
import os
import uuid

app = Flask(__name__)

# MySQL Configuration
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PORT'] = 3306
app.config['MYSQL_DB'] = 'project_management'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.secret_key = 'your_secret_key_here'

mysql = MySQL(app)

# Create upload folder if not exists
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

@app.route('/')
def home():
    return render_template('base.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']
        
        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE email = %s AND password = %s AND role = %s", (email, password, role))
        user = cur.fetchone()
        cur.close()
        
        if user:
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['role'] = user['role']
            
            if user['role'] == 'instructor':
                return redirect(url_for('instructor_dashboard'))
            else:
                return redirect(url_for('student_dashboard'))
        else:
            flash('Invalid credentials. Please try again.', 'danger')
    
    return render_template('login.html')

@app.route('/instructor/dashboard')
def instructor_dashboard():
    if 'user_id' not in session or session['role'] != 'instructor':
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    
    # Get projects
    cur.execute("""
        SELECT p.*, COUNT(sp.id) AS submission_count 
        FROM projects p
        LEFT JOIN student_projects sp ON p.id = sp.project_id
        WHERE p.instructor_id = %s
        GROUP BY p.id
    """, (session['user_id'],))
    projects = cur.fetchall()
    
    # Get submissions
    cur.execute("""
        SELECT sp.*, u.name AS student_name, p.title 
        FROM student_projects sp
        JOIN users u ON sp.student_id = u.id
        JOIN projects p ON sp.project_id = p.id
        WHERE p.instructor_id = %s
    """, (session['user_id'],))
    submissions = cur.fetchall()
    
    cur.close()
    
    return render_template('instructor/dashboard.html', 
                          name=session['name'], 
                          projects=projects, 
                          submissions=submissions)

@app.route('/instructor/add_project', methods=['POST'])
def add_project():
    if 'user_id' not in session or session['role'] != 'instructor':
        return redirect(url_for('login'))
    
    title = request.form['title']
    description = request.form['description']
    due_date = request.form['due_date']
    
    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO projects (title, description, due_date, instructor_id)
        VALUES (%s, %s, %s, %s)
    """, (title, description, due_date, session['user_id']))
    mysql.connection.commit()
    cur.close()
    
    flash('Project added successfully!', 'success')
    return redirect(url_for('instructor_dashboard'))

@app.route('/instructor/delete_project/<int:project_id>')
def delete_project(project_id):
    if 'user_id' not in session or session['role'] != 'instructor':
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM projects WHERE id = %s AND instructor_id = %s", 
               (project_id, session['user_id']))
    mysql.connection.commit()
    cur.close()
    
    flash('Project deleted successfully!', 'success')
    return redirect(url_for('instructor_dashboard'))

@app.route('/instructor/update_marks', methods=['POST'])
def update_marks():
    if 'user_id' not in session or session['role'] != 'instructor':
        return redirect(url_for('login'))
    
    submission_id = request.form['submission_id']
    marks = request.form['marks']
    
    cur = mysql.connection.cursor()
    cur.execute("""
        UPDATE student_projects 
        SET marks = %s 
        WHERE id = %s 
        AND project_id IN (SELECT id FROM projects WHERE instructor_id = %s)
    """, (marks, submission_id, session['user_id']))
    mysql.connection.commit()
    cur.close()
    
    flash('Marks updated successfully!', 'success')
    return redirect(url_for('instructor_dashboard'))

@app.route('/student/dashboard')
def student_dashboard():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    
    # Get available projects
    cur.execute("""
        SELECT p.* 
        FROM projects p
        WHERE p.id NOT IN (
            SELECT project_id 
            FROM student_projects 
            WHERE student_id IS NOT NULL
        )
    """)
    available_projects = cur.fetchall()
    
    # Get student's project
    cur.execute("""
        SELECT sp.*, p.title, p.description, p.due_date 
        FROM student_projects sp
        JOIN projects p ON sp.project_id = p.id
        WHERE sp.student_id = %s
    """, (session['user_id'],))
    student_project = cur.fetchone()
    
    cur.close()
    
    return render_template('student/dashboard.html', 
                         name=session['name'], 
                         available_projects=available_projects,
                         student_project=student_project)

@app.route('/student/select_project', methods=['POST'])
def select_project():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    project_id = request.form['project_id']
    
    cur = mysql.connection.cursor()
    
    # Check if project is still available
    cur.execute("SELECT * FROM student_projects WHERE project_id = %s", (project_id,))
    if cur.fetchone():
        flash('Project is no longer available', 'danger')
        return redirect(url_for('student_dashboard'))
    
    # Assign project to student
    cur.execute("""
        INSERT INTO student_projects (project_id, student_id)
        VALUES (%s, %s)
    """, (project_id, session['user_id']))
    mysql.connection.commit()
    cur.close()
    
    flash('Project selected successfully!', 'success')
    return redirect(url_for('student_dashboard'))

@app.route('/student/submit_report', methods=['POST'])
def submit_report():
    if 'user_id' not in session or session['role'] != 'student':
        return redirect(url_for('login'))
    
    if 'report' not in request.files:
        flash('No file part', 'danger')
        return redirect(url_for('student_dashboard'))
    
    report = request.files['report']
    if report.filename == '':
        flash('No selected file', 'danger')
        return redirect(url_for('student_dashboard'))
    
    if report and report.filename.endswith('.pdf'):
        # Generate unique filename
        filename = f"{session['user_id']}_{uuid.uuid4().hex}.pdf"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        report.save(filepath)
        
        cur = mysql.connection.cursor()
        cur.execute("""
            UPDATE student_projects 
            SET report_filename = %s, submission_date = NOW()
            WHERE student_id = %s
        """, (filename, session['user_id']))
        mysql.connection.commit()
        cur.close()
        
        flash('Report submitted successfully!', 'success')
    else:
        flash('Only PDF files are allowed', 'danger')
    
    return redirect(url_for('student_dashboard'))

@app.route('/view_report/<filename>')
def view_report(filename):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # For security, verify the user has permission to view this report
    if session['role'] == 'student':
        cur = mysql.connection.cursor()
        cur.execute("""
            SELECT 1 FROM student_projects 
            WHERE report_filename = %s AND student_id = %s
        """, (filename, session['user_id']))
        if not cur.fetchone():
            return "Unauthorized", 403
        cur.close()
    
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

if __name__ == '__main__':
    app.run(debug=True)