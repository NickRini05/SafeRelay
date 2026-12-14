# -*- encoding: utf-8 -*-
"""
Copyright (c) 2019 - present AppSeed.us
"""

# Flask modules
from flask   import render_template, request, redirect, url_for, flash, session
from jinja2  import TemplateNotFound
import pymysql
import secrets
from werkzeug.security import check_password_hash, generate_password_hash

# App modules
from app import app
from app.db import getConnection
# from app.models import Profiles

# Home page (links to every module)
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/technicians')
def technician_list():
    name = request.args.get('name', '')
    status = request.args.get('status', '')
    role = request.args.get('role', '')
    department_id = request.args.get('department', '')
    specialty_id = request.args.get('specialty', '')
    pattern = '%' + name + '%'

    db = connect_db()
    cursor = db.cursor()
    cursor.execute("""
        SELECT firstname, lastname, email, techrole, accountstatus, departmentid
        FROM technician
        WHERE (firstname LIKE %s OR lastname LIKE %s)
          AND (%s = '' OR accountstatus = %s)
          AND (%s = '' OR techrole = %s)
          AND (%s = '' OR departmentid = %s)
        ORDER BY lastname, firstname, email
    """, (pattern, pattern, status, status, role, role, department_id, department_id))
    technicians = cursor.fetchall()

    cursor.execute("""
        SELECT departmentid, deptname, departmentid = %s AS is_selected
        FROM department
        ORDER BY deptname
    """, (department_id,))
    departments = cursor.fetchall()

    cursor.execute("""
        SELECT specialtyid, specialtyname, specialtyid = %s AS is_selected
        FROM specialty
        ORDER BY specialtyname
    """, (specialty_id,))
    specialties = cursor.fetchall()

    cursor.execute("SELECT email, specialtyid FROM techspecialty")
    specialty_assignments = cursor.fetchall()

    specialty_names = {}
    for specialty in specialties:
        specialty_names[specialty['specialtyid']] = specialty['specialtyname']

    matching_technicians = []
    for technician in technicians:
        technician['specialties'] = []
        matches_specialty = specialty_id == ''

        for assignment in specialty_assignments:
            if assignment['email'] == technician['email']:
                assigned_id = assignment['specialtyid']
                technician['specialties'].append(specialty_names[assigned_id])
                if str(assigned_id) == specialty_id:
                    matches_specialty = True

        if matches_specialty:
            matching_technicians.append(technician)

    cursor.close()
    db.close()

    sort = request.args.get('sort', 'name_asc')
    if sort == 'name_desc':
        matching_technicians.reverse()
    else:
        sort = 'name_asc'

    page_size = 10
    requested_page = request.args.get('page', 1, type=int)
    total_pages = max(1, (len(matching_technicians) + page_size - 1) // page_size)
    page = min(max(requested_page, 1), total_pages)
    start = (page - 1) * page_size

    filters = {
        'name': name,
        'department': department_id,
        'role': role,
        'specialty': specialty_id,
        'status': status,
        'sort': sort
    }

    first_page = max(1, page - 2)
    last_page = min(total_pages, page + 2)
    page_links = {}
    for number in range(first_page, last_page + 1):
        page_links[number] = url_for('technician_list', page=number, **filters)

    return render_template(
        'technician_list.html',
        technicians=matching_technicians[start:start + page_size],
        specialties=specialties,
        departments=departments,
        name=name,
        status=status,
        role=role,
        sort=sort,
        page=page,
        total_pages=total_pages,
        page_links=page_links
    )

@app.route('/technician_profile', methods=['GET', 'POST'])
def technician_profile():
    email = request.args.get('email', '')
    saving = request.method == 'POST'
    editing = saving or request.args.get('edit') == '1'

    db = connect_db()
    cursor = db.cursor()

    try:
        if editing:
            admin_email = session.get('email')
            if not admin_email:
                return redirect(url_for('login'))

            admin_query = """
                SELECT email, sessionversion, mustchangepassword
                FROM technician
                WHERE LOWER(techrole) = 'admin' AND accountstatus = 'Active'
                ORDER BY email
            """
            if saving:
                admin_query += " FOR UPDATE"

            cursor.execute(admin_query)
            active_admins = cursor.fetchall()
            admins_by_email = {admin['email']: admin for admin in active_admins}
            signed_in_admin = admins_by_email.get(admin_email)

            if (not signed_in_admin
                    or signed_in_admin['sessionversion'] != session.get('sessionversion')
                    or signed_in_admin['mustchangepassword']):
                return 'An active administrator must sign in to edit technicians.', 403

            if saving:
                token = session.get('edit_technician_token')
                if not token or request.form.get('form_token') != token:
                    return 'This form expired. Reopen Edit Technician and try again.', 400
            elif 'edit_technician_token' not in session:
                session['edit_technician_token'] = secrets.token_hex(32)

        cursor.execute("""
            SELECT firstname, lastname, email, jobtitle, departmentid, techrole, accountstatus
            FROM technician
            WHERE email = %s
        """, (email,))
        technician = cursor.fetchone()

        if not technician:
            return 'Technician not found.', 404

        cursor.execute("""
            SELECT departmentid, deptname
            FROM department
            ORDER BY deptname
        """)
        departments = cursor.fetchall()

        cursor.execute("""
            SELECT specialtyid, specialtyname
            FROM specialty
            ORDER BY specialtyname
        """)
        specialty_options = cursor.fetchall()

        if saving:
            job_title = request.form.get('jobtitle', '').strip()
            department_id = request.form.get('departmentid', '')
            role = request.form.get('techrole', '')
            specialty_ids = list(dict.fromkeys(request.form.getlist('specialty_ids')))

            valid_departments = [str(row['departmentid']) for row in departments]
            valid_specialties = [str(row['specialtyid']) for row in specialty_options]
            errors = []

            if len(job_title) > 60:
                errors.append('Job title must be 60 characters or fewer.')
            if department_id and department_id not in valid_departments:
                errors.append('Select a valid department.')
            if role not in ('technician', 'shiftlead', 'admin'):
                errors.append('Select a valid role.')
            if any(specialty_id not in valid_specialties for specialty_id in specialty_ids):
                errors.append('Select only specialties from the list.')
            if (role in ('technician', 'shiftlead')
                    and technician['email'] in admins_by_email
                    and len(active_admins) == 1):
                errors.append('The last active administrator must keep the Administrator role.')

            if errors:
                for error in errors:
                    flash(error, 'danger')
                return redirect(url_for('technician_profile', email=technician['email'], edit=1))

            try:
                cursor.execute("""
                    UPDATE technician
                    SET jobtitle = %s, departmentid = %s, techrole = %s,
                        updatedat = CURRENT_TIMESTAMP
                    WHERE email = %s
                """, (job_title or None, department_id or None, role, technician['email']))

                cursor.execute("DELETE FROM techspecialty WHERE email = %s", (technician['email'],))

                for specialty_id in specialty_ids:
                    cursor.execute("""
                        INSERT INTO techspecialty (email, specialtyid)
                        VALUES (%s, %s)
                    """, (technician['email'], specialty_id))

                db.commit()
            except pymysql.MySQLError:
                db.rollback()
                app.logger.exception('Could not save technician profile')
                flash('Changes could not be saved. Please try again.', 'danger')
                return redirect(url_for('technician_profile', email=technician['email'], edit=1))

            flash('Technician updated successfully.', 'success')
            return redirect(url_for('technician_profile', email=technician['email']))

        department = None
        for option in departments:
            if option['departmentid'] == technician['departmentid']:
                department = option
                break

        cursor.execute("""
            SELECT specialty.specialtyid, specialty.specialtyname
            FROM specialty, techspecialty
            WHERE specialty.specialtyid = techspecialty.specialtyid
              AND techspecialty.email = %s
            ORDER BY specialty.specialtyname
        """, (technician['email'],))
        specialties = cursor.fetchall()
        assigned_ids = [specialty['specialtyid'] for specialty in specialties]

        cursor.execute("""
            SELECT supportgroup.groupname
            FROM supportgroup, groupmember
            WHERE supportgroup.groupid = groupmember.groupid
              AND groupmember.email = %s
              AND groupmember.memberstatus = 'Active'
              AND supportgroup.groupstatus = 'Active'
            ORDER BY supportgroup.groupname
        """, (technician['email'],))
        support_groups = cursor.fetchall()

        return render_template(
            'technician_profile.html',
            technician=technician,
            department=department,
            departments=departments,
            specialties=specialties,
            specialty_options=specialty_options,
            assigned_ids=assigned_ids,
            support_groups=support_groups,
            editing=editing,
            form_token=session.get('edit_technician_token', '')
        )
    finally:
        cursor.close()
        db.close()

@app.route('/deactivate_technician', methods=['GET', 'POST'])
def deactivate_technician():
    email = request.args.get('email', '')
    admin_email = session.get('email')
    confirming = request.method == 'POST'

    if not admin_email:
        return redirect(url_for('login'))

    db = connect_db()
    cursor = db.cursor()

    try:
        lock = " FOR UPDATE" if confirming else ""
        cursor.execute("""
            SELECT email, sessionversion, mustchangepassword
            FROM technician
            WHERE LOWER(techrole) = 'admin' AND accountstatus = 'Active'
            ORDER BY email
        """ + lock)
        admins = {row['email']: row for row in cursor.fetchall()}
        signed_in_admin = admins.get(admin_email)

        if (not signed_in_admin
                or signed_in_admin['sessionversion'] != session.get('sessionversion')
                or signed_in_admin['mustchangepassword']):
            return 'An active administrator must sign in to deactivate technicians.', 403

        if confirming:
            token = session.get('deactivate_technician_token')
            if not token or request.form.get('form_token') != token:
                return 'This form expired. Reopen Deactivate Technician and try again.', 400
        elif 'deactivate_technician_token' not in session:
            session['deactivate_technician_token'] = secrets.token_hex(32)

        cursor.execute("""
            SELECT email, firstname, lastname, accountstatus
            FROM technician
            WHERE email = %s
        """ + lock, (email,))
        technician = cursor.fetchone()

        if not technician:
            return 'Technician not found.', 404

        email = technician['email']

        cursor.execute("""
            SELECT handoffid
            FROM handoff
            WHERE (fromemail = %s OR toemail = %s)
              AND handoffstatus = 'Pending'
            ORDER BY handoffid
        """ + lock, (email, email))
        pending_handoffs = cursor.fetchall()

        cursor.execute("""
            SELECT ticketid, tickettitle, ticketstatus
            FROM ticket
            WHERE assignedemail = %s
              AND LOWER(TRIM(ticketstatus)) NOT IN ('closed', 'resolved')
            ORDER BY ticketid
        """ + lock, (email,))
        open_tickets = cursor.fetchall()

        cursor.execute("""
            SELECT groupname
            FROM supportgroup
            WHERE owneremail = %s AND groupstatus = 'Active'
            ORDER BY groupname
        """ + lock, (email,))
        owned_groups = cursor.fetchall()

        blockers = []
        if technician['accountstatus'] != 'Active':
            blockers.append('This technician is already inactive.')
        if email in admins and len(admins) == 1:
            blockers.append('The last active administrator cannot be deactivated.')
        if pending_handoffs:
            blockers.append('Reassign the pending handoffs listed below before deactivating.')
        if owned_groups:
            blockers.append('Transfer ownership of the active support groups listed below before deactivating.')

        if confirming and not blockers:
            try:
                cursor.execute("""
                    UPDATE technician
                    SET accountstatus = 'Inactive',
                        sessionversion = sessionversion + 1,
                        updatedat = CURRENT_TIMESTAMP
                    WHERE email = %s
                """, (email,))

                cursor.execute("""
                    UPDATE groupmember
                    SET memberstatus = 'Inactive'
                    WHERE email = %s AND memberstatus = 'Active'
                """, (email,))

                db.commit()
            except pymysql.MySQLError:
                db.rollback()
                app.logger.exception('Could not deactivate technician')
                blockers.append('The account could not be deactivated. Reopen the page and try again.')
            else:
                if email == admin_email:
                    session.clear()
                    return redirect(url_for('login'))

                flash('Technician deactivated successfully.', 'success')
                return redirect(url_for('technician_profile', email=email))

        return render_template(
            'deactivate_technician.html',
            technician=technician,
            blockers=blockers,
            pending_handoffs=pending_handoffs,
            open_tickets=open_tickets,
            owned_groups=owned_groups,
            form_token=session['deactivate_technician_token']
        )
    finally:
        cursor.close()
        db.close()

@app.route('/staffing_dashboard')
def staffing_dashboard():
    department_id = request.args.get('department', '')
    role = request.args.get('role', '')

    db = connect_db()
    cursor = db.cursor()

    cursor.execute("""
        SELECT departmentid, deptname, departmentid = %s AS is_selected
        FROM department
        ORDER BY deptname
    """, (department_id,))
    departments = cursor.fetchall()

    cursor.execute("""
        SELECT department.deptname AS category, COUNT(*) AS total
        FROM department, technician
        WHERE department.departmentid = technician.departmentid
          AND technician.accountstatus = 'Active'
          AND (%s = '' OR technician.departmentid = %s)
          AND (%s = '' OR technician.techrole = %s)
        GROUP BY department.departmentid, department.deptname
        ORDER BY department.deptname
    """, (department_id, department_id, role, role))
    department_counts = cursor.fetchall()

    cursor.execute("""
        SELECT specialty.specialtyname AS category, COUNT(*) AS total
        FROM specialty, techspecialty, technician
        WHERE specialty.specialtyid = techspecialty.specialtyid
          AND techspecialty.email = technician.email
          AND technician.accountstatus = 'Active'
          AND (%s = '' OR technician.departmentid = %s)
          AND (%s = '' OR technician.techrole = %s)
        GROUP BY specialty.specialtyid, specialty.specialtyname
        ORDER BY specialty.specialtyname
    """, (department_id, department_id, role, role))
    specialty_counts = cursor.fetchall()

    cursor.close()
    db.close()
    return render_template(
        'staffing_dashboard.html',
        departments=departments,
        role=role,
        department_counts=department_counts,
        specialty_counts=specialty_counts
    )

@app.route('/add_technician', methods=['GET', 'POST'])
def add_technician():
    email = session.get('email')
    if not email:
        return redirect(url_for('login'))

    db = connect_db()
    cursor = db.cursor()

    try:
        cursor.execute("""
            SELECT techrole, accountstatus, sessionversion, mustchangepassword
            FROM technician
            WHERE email = %s
        """, (email,))
        signed_in_user = cursor.fetchone()

        if (not signed_in_user
                or signed_in_user['accountstatus'] != 'Active'
                or signed_in_user['sessionversion'] != session.get('sessionversion')):
            session.clear()
            return redirect(url_for('login'))

        if signed_in_user['techrole'].lower() != 'admin':
            return 'Only administrators can add technicians.', 403

        if signed_in_user['mustchangepassword']:
            return 'Change your temporary password before adding technicians.', 403

        cursor.execute("SELECT departmentid, deptname FROM department ORDER BY deptname")
        departments = cursor.fetchall()
        cursor.execute("SELECT specialtyid, specialtyname FROM specialty ORDER BY specialtyname")
        specialties = cursor.fetchall()

        form = {}
        selected_specialties = []
        errors = []

        if request.method == 'GET':
            if 'add_technician_token' not in session:
                session['add_technician_token'] = secrets.token_hex(32)
        else:
            token = session.get('add_technician_token')
            submitted_token = request.form.get('form_token', '')
            if not token or submitted_token != token:
                return 'This form expired. Reopen Add Technician and try again.', 400

            form = {
                'firstname': request.form.get('firstname', '').strip(),
                'lastname': request.form.get('lastname', '').strip(),
                'email': request.form.get('email', '').strip().lower(),
                'jobtitle': request.form.get('jobtitle', '').strip(),
                'departmentid': request.form.get('departmentid', ''),
                'techrole': request.form.get('techrole', '')
            }
            password = request.form.get('password', '')
            selected_specialties = request.form.getlist('specialty_ids')

            for field, label, limit in (
                ('firstname', 'First name', 40),
                ('lastname', 'Last name', 40),
                ('email', 'Email', 80),
                ('jobtitle', 'Job title', 60)
            ):
                if field != 'jobtitle' and not form[field]:
                    errors.append(label + ' is required.')
                elif len(form[field]) > limit:
                    errors.append(f'{label} must be {limit} characters or fewer.')

            address = form['email']
            if address:
                local, separator, domain = address.partition('@')
                domain_parts = domain.split('.')
                if (not separator or not local or '@' in domain
                        or len(domain_parts) < 2 or '' in domain_parts
                        or any(character.isspace() for character in address)):
                    errors.append('Enter a valid email address.')

            if not password.strip():
                errors.append('Temporary password is required.')

            if form['techrole'] not in ('technician', 'shiftlead', 'admin'):
                errors.append('Select a valid role.')

            department_ids = [str(row['departmentid']) for row in departments]
            if form['departmentid'] and form['departmentid'] not in department_ids:
                errors.append('Select a valid department.')

            specialty_ids = [str(row['specialtyid']) for row in specialties]
            for specialty_id in selected_specialties:
                if specialty_id not in specialty_ids:
                    errors.append('Select only specialties from the list.')
                    break

            if not errors:
                try:
                    cursor.execute("""
                        INSERT INTO technician
                            (email, firstname, lastname, passwordhash, jobtitle,
                             departmentid, techrole, accountstatus, mustchangepassword)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 'Active', 1)
                    """, (
                        address, form['firstname'], form['lastname'],
                        generate_password_hash(password), form['jobtitle'] or None,
                        form['departmentid'] or None, form['techrole']
                    ))

                    for specialty_id in dict.fromkeys(selected_specialties):
                        cursor.execute("""
                            INSERT INTO techspecialty (email, specialtyid)
                            VALUES (%s, %s)
                        """, (address, specialty_id))

                    db.commit()
                except pymysql.err.IntegrityError as error:
                    db.rollback()
                    if error.args[0] == 1062:
                        errors.append('A technician with that email already exists.')
                    else:
                        errors.append('The department or specialty changed. Reload the form and try again.')
                else:
                    flash('Technician added successfully.', 'success')
                    return redirect(url_for('technician_profile', email=address))

        return render_template(
            'add_technician.html',
            departments=departments,
            specialties=specialties,
            form=form,
            selected_specialties=selected_specialties,
            errors=errors,
            form_token=session['add_technician_token']
        )
    finally:
        cursor.close()
        db.close()

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        return render_template('login.html', email='', error='')

    email = request.form.get('email', '').strip()
    password = request.form.get('password', '')

    db = connect_db()
    cursor = db.cursor()
    cursor.execute("""
        SELECT email, passwordhash, accountstatus, sessionversion, mustchangepassword, techrole
        FROM technician
        WHERE email = %s
    """, (email,))
    technician = cursor.fetchone()
    cursor.close()
    db.close()

    if (
        not technician
        or technician['accountstatus'] != 'Active'
        or not check_password_hash(technician['passwordhash'], password)
    ):
        return render_template(
            'login.html',
            email=email,
            error='Invalid email or password.'
        )

    session.clear()
    session['email'] = technician['email']
    session['sessionversion'] = technician['sessionversion']
    session['mustchangepassword'] = bool(technician['mustchangepassword'])

    if session['mustchangepassword']:
        return redirect(url_for('change_password'))

    return signed_in_home(technician['techrole'])

@app.before_request
def check_technician_session():
    if request.endpoint in (None, 'static', 'login', 'logout'):
        return

    email = session.get('email')
    if not email:
        return redirect(url_for('login'))

    db = connect_db()
    cursor = db.cursor()
    try:
        cursor.execute("""
            SELECT accountstatus, sessionversion, mustchangepassword, techrole
            FROM technician
            WHERE email = %s
        """, (email,))
        technician = cursor.fetchone()
    finally:
        cursor.close()
        db.close()

    if (not technician
            or technician['accountstatus'] != 'Active'
            or technician['sessionversion'] != session.get('sessionversion')):
        session.clear()
        return redirect(url_for('login'))

    if 'logout_token' not in session:
        session['logout_token'] = secrets.token_hex(32)

    role = technician['techrole'].lower()
    session['techrole'] = role

    if technician['mustchangepassword']:
        if request.endpoint != 'change_password':
            return redirect(url_for('change_password'))
        return

    if request.endpoint == 'change_password':
        return signed_in_home(role)

    management_pages = (
        'technician_list', 'technician_profile', 'staffing_dashboard',
        'group_dashboard', 'communication_dashboard'
    )
    if request.endpoint in management_pages and role not in ('admin', 'shiftlead'):
        return 'Only administrators and shift leads can access this page.', 403


@app.route('/change_password', methods=['GET', 'POST'])
def change_password():
    if request.method == 'GET':
        if 'change_password_token' not in session:
            session['change_password_token'] = secrets.token_hex(32)
        return render_template(
            'change_password.html',
            form_token=session['change_password_token'],
            error=''
        )

    token = session.get('change_password_token')
    if not token or request.form.get('form_token') != token:
        return 'This form expired. Reopen Change Password and try again.', 400

    new_password = request.form.get('new_password', '')
    confirmation = request.form.get('confirm_password', '')

    if not new_password.strip():
        return render_template(
            'change_password.html', form_token=token, error='Enter a new password.'
        )

    if new_password != confirmation:
        return render_template(
            'change_password.html', form_token=token, error='The passwords do not match.'
        )

    email = session['email']
    version = session['sessionversion']
    db = connect_db()
    cursor = db.cursor()

    try:
        cursor.execute("""
            SELECT passwordhash, techrole
            FROM technician
            WHERE email = %s AND sessionversion = %s
              AND accountstatus = 'Active' AND mustchangepassword = 1
        """, (email, version))
        technician = cursor.fetchone()

        if not technician:
            session.clear()
            return redirect(url_for('login'))

        if check_password_hash(technician['passwordhash'], new_password):
            return render_template(
                'change_password.html', form_token=token,
                error='Choose a password different from your temporary password.'
            )

        cursor.execute("""
            UPDATE technician
            SET passwordhash = %s, mustchangepassword = 0,
                sessionversion = sessionversion + 1
            WHERE email = %s AND sessionversion = %s
              AND accountstatus = 'Active' AND mustchangepassword = 1
        """, (generate_password_hash(new_password), email, version))

        if cursor.rowcount != 1:
            db.rollback()
            session.clear()
            return redirect(url_for('login'))

        db.commit()
    finally:
        cursor.close()
        db.close()

    session.clear()
    session['email'] = email
    session['sessionversion'] = version + 1
    session['mustchangepassword'] = False
    return signed_in_home(technician['techrole'])

@app.route('/logout', methods=['POST'])
def logout():
    if not session.get('email'):
        return redirect(url_for('login'))

    token = session.get('logout_token')
    if not token or request.form.get('form_token') != token:
        return 'This form expired. Reload the page and try again.', 400

    session.clear()
    return redirect(url_for('login'))

def signed_in_home(role):
    return redirect(url_for('index'))

def connect_db():
    return getConnection()
