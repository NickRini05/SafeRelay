# -*- encoding: utf-8 -*-
from flask import render_template, request, redirect, url_for, session
from app import app
from app.db import getConnection, query, execute


def current_user():
    return session["email"]


GROUP_VISIBILITY_JOIN = """
    LEFT JOIN groupmember viewer ON viewer.groupid = g.groupid
        AND viewer.email = %s AND viewer.memberstatus = 'Active'
"""
GROUP_VISIBILITY = """
    (g.privacylevel = 'Internal' OR viewer.groupmemberid IS NOT NULL
     OR g.owneremail = %s OR %s = 'admin')
"""


def group_visibility_params():
    return (current_user(), current_user(), session.get('techrole'))


def can_edit_group(group):
    return session.get('techrole') == 'admin' or group['owneremail'] == current_user()


def group_for_management(gid):
    return query("SELECT owneremail, groupstatus FROM supportgroup WHERE groupid = %s",
                 (gid,), one=True)


# ---------- UC-G4 Search Groups ----------
@app.route('/groups')
def groups():
    name = request.args.get('name', '').strip()
    gtype = request.args.get('type', '')
    status = request.args.get('status', 'Active')
    privacy = request.args.get('privacy', '')
    owner = request.args.get('owner', '')
    sql = """SELECT g.groupid, g.groupname, g.grouptype, g.grouptypevalue, g.groupstatus, g.owneremail,
             (SELECT COUNT(*) FROM groupmember m WHERE m.groupid = g.groupid AND m.memberstatus = 'Active') AS members
             FROM supportgroup g """ + GROUP_VISIBILITY_JOIN + """
             WHERE """ + GROUP_VISIBILITY + " AND g.groupname LIKE %s"
    params = list(group_visibility_params()) + ["%" + name + "%"]
    if gtype:
        sql += " AND g.grouptype = %s"
        params.append(gtype)
    if status:
        sql += " AND g.groupstatus = %s"
        params.append(status)
    if privacy:
        sql += " AND g.privacylevel = %s"
        params.append(privacy)
    if owner:
        sql += " AND g.owneremail = %s"
        params.append(owner)
    rows = query(sql + " ORDER BY g.groupname", params)
    owners = query("SELECT email, firstname, lastname FROM technician WHERE accountstatus='Active' ORDER BY lastname")
    return render_template('groups/groups.html', groups=rows, name=name, gtype=gtype, status=status,
                           privacy=privacy, owner=owner, owners=owners)


# ---------- UC-G1 Create Group / UC-G2 Modify Group ----------
@app.route('/groups/new', methods=['GET', 'POST'])
@app.route('/groups/<int:gid>/edit', methods=['GET', 'POST'])
def group_form(gid=0):
    if not gid and session.get('techrole') not in ('admin', 'shiftlead'):
        return 'Only administrators and shift leads can create groups.', 403

    error = ''
    g = {'groupname': '', 'groupdesc': '', 'grouptype': 'Location', 'grouptypevalue': '',
         'privacylevel': 'Internal', 'owneremail': current_user()}
    if gid:
        g = query("SELECT * FROM supportgroup WHERE groupid = %s", (gid,), one=True)
        if not g:
            return redirect(url_for('groups'))
        if not can_edit_group(g):
            return 'Only the group owner or an administrator can edit this group.', 403
        if g['groupstatus'] == 'Archived':          # archived groups are read-only
            return redirect(url_for('group_detail', gid=gid))

    if request.method == 'POST':
        f = request.form
        g = {'groupname': f['groupname'].strip(), 'groupdesc': f['groupdesc'].strip(), 'grouptype': f['grouptype'],
             'grouptypevalue': f['grouptypevalue'].strip(), 'privacylevel': f['privacylevel'], 'owneremail': f['owneremail']}
        dup = query("SELECT COUNT(*) AS n FROM supportgroup WHERE groupname = %s AND groupid <> %s",
                    (g['groupname'], gid), one=True)['n']
        if not g['groupname'] or not g['grouptypevalue']:
            error = "Group name and location/category are required."
        elif dup:
            error = "A group with that name already exists."
        elif g['privacylevel'] not in ('Internal', 'Confidential', 'Restricted', 'Private'):
            error = "Choose a valid privacy level."
        elif not query("SELECT email FROM technician WHERE email = %s AND accountstatus = 'Active'",
                       (g['owneremail'],), one=True):
            error = "Choose an active technician as the owner."
        elif gid:   # modify
            execute("""UPDATE supportgroup SET groupname=%s, groupdesc=%s, grouptype=%s, grouptypevalue=%s,
                       privacylevel=%s, owneremail=%s WHERE groupid=%s""", (*g.values(), gid))
            # keep the Owner role in sync with the owner field
            execute("UPDATE groupmember SET memberrole='Member' WHERE groupid=%s AND memberrole='Owner'", (gid,))
            execute("UPDATE groupmember SET memberrole='Owner', memberstatus='Active' WHERE groupid=%s AND email=%s",
                    (gid, g['owneremail']))
            if not query("SELECT 1 FROM groupmember WHERE groupid=%s AND email=%s", (gid, g['owneremail']), one=True):
                execute("INSERT INTO groupmember (groupid, email, memberrole, joinedat) VALUES (%s,%s,'Owner',NOW())",
                        (gid, g['owneremail']))
            return redirect(url_for('group_detail', gid=gid))
        else:       # add
            new_id = execute("""INSERT INTO supportgroup (groupname, groupdesc, grouptype, grouptypevalue, privacylevel, owneremail, createdat)
                                VALUES (%s,%s,%s,%s,%s,%s,NOW())""", tuple(g.values()))
            execute("INSERT INTO groupmember (groupid, email, memberrole, joinedat) VALUES (%s,%s,'Owner',NOW())",
                    (new_id, g['owneremail']))
            return redirect(url_for('group_form', gid=new_id))   # reopen so members can be added

    techs = query("SELECT email, firstname, lastname FROM technician WHERE accountstatus='Active' ORDER BY lastname")
    members = query("""SELECT m.groupmemberid, m.memberrole, m.email, t.firstname, t.lastname FROM groupmember m
                       JOIN technician t ON t.email = m.email WHERE m.groupid = %s AND m.memberstatus='Active'""", (gid,)) if gid else []
    current = [m['email'] for m in members]
    return render_template('groups/groupform.html', g=g, gid=gid, error=error, techs=techs, members=members, current=current)


@app.route('/groups/<int:gid>/members/add', methods=['POST'])
def member_add(gid):
    group = group_for_management(gid)
    if not group or group['groupstatus'] != 'Active':
        return redirect(url_for('group_detail', gid=gid))
    if not can_edit_group(group):
        return 'Only the group owner or an administrator can manage members.', 403

    email = request.form.get('email', '')
    if not query("SELECT email FROM technician WHERE email = %s AND accountstatus = 'Active'",
                 (email,), one=True):
        return 'Choose an active technician to add.', 400
    # re-activate if the person was removed before, otherwise insert
    execute("UPDATE groupmember SET memberstatus='Active' WHERE groupid=%s AND email=%s", (gid, email))
    if not query("SELECT 1 FROM groupmember WHERE groupid=%s AND email=%s", (gid, email), one=True):
        execute("INSERT INTO groupmember (groupid, email, memberrole, joinedat) VALUES (%s,%s,'Member',NOW())", (gid, email))
    return redirect(url_for('group_form', gid=gid))


@app.route('/groups/<int:gid>/members/<int:mid>/remove', methods=['POST'])
def member_remove(gid, mid):
    group = group_for_management(gid)
    if not group or group['groupstatus'] != 'Active':
        return redirect(url_for('group_detail', gid=gid))
    if not can_edit_group(group):
        return 'Only the group owner or an administrator can manage members.', 403

    execute("""
        UPDATE groupmember SET memberstatus = 'Inactive'
        WHERE groupmemberid = %s AND groupid = %s AND memberrole <> 'Owner' AND email <> %s
        """, (mid, gid, group['owneremail']))
    return redirect(url_for('group_form', gid=gid))


# ---------- UC-G3 Archive Group (soft delete) ----------
@app.route('/groups/<int:gid>')
def group_detail(gid):
    g = query("""SELECT g.*, t.firstname, t.lastname FROM supportgroup g
                 JOIN technician t ON t.email = g.owneremail
                 """ + GROUP_VISIBILITY_JOIN + " WHERE " + GROUP_VISIBILITY + " AND g.groupid = %s",
              group_visibility_params() + (gid,), one=True)
    if not g:
        return 'Group not found.', 404
    members = query("""SELECT t.firstname, t.lastname, m.memberrole, m.joinedat, m.memberstatus FROM groupmember m
                       JOIN technician t ON t.email = m.email WHERE m.groupid = %s ORDER BY m.memberrole, t.lastname""", (gid,))
    tickets = query("SELECT ticketid, tickettitle FROM ticket WHERE groupid = %s AND ticketstatus = 'Open'", (gid,))
    active = len([m for m in members if m['memberstatus'] == 'Active'])
    return render_template('groups/groupdetail.html', g=g, members=members, tickets=tickets, active=active)


@app.route('/groups/<int:gid>/archive', methods=['POST'])
def group_archive(gid):
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute("""
                UPDATE supportgroup SET groupstatus = 'Archived'
                WHERE groupid = %s AND groupstatus = 'Active'
                  AND (owneremail = %s OR %s = 'admin')
                """, (gid, current_user(), session.get('techrole')))
            if cursor.rowcount != 1:
                db.rollback()
                return 'This group is unavailable or you do not have permission to archive it.', 403

            cursor.execute("UPDATE groupmember SET memberstatus = 'Inactive' WHERE groupid = %s",
                           (gid,))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return redirect(url_for('groups'))


# ---------- UC-G5 Group Charts ----------
@app.route('/groups/dashboard')
def group_dashboard():
    gtype = request.args.get('type', '')
    visible_groups = GROUP_VISIBILITY_JOIN + " WHERE g.groupstatus = 'Active' AND " + GROUP_VISIBILITY
    params = group_visibility_params()
    counts = "SELECT g.grouptypevalue AS label, COUNT(*) AS n FROM supportgroup g " + visible_groups
    by_location = query(counts + """
        AND g.grouptype = 'Location' GROUP BY g.grouptypevalue ORDER BY n DESC, label LIMIT 8
        """, params)
    by_category = query(counts + """
        AND g.grouptype = 'Category' GROUP BY g.grouptypevalue
        """, params)
    per_group = query("""
        SELECT g.groupname AS label, COUNT(m.groupmemberid) AS n FROM supportgroup g
        LEFT JOIN groupmember m ON m.groupid = g.groupid AND m.memberstatus = 'Active'
        """ + visible_groups + """
        AND (%s = '' OR g.grouptype = %s)
        GROUP BY g.groupid, g.groupname ORDER BY n DESC LIMIT 10
        """, params + (gtype, gtype))
    return render_template('groups/groupdashboard.html', gtype=gtype,
                           by_location=by_location, by_category=by_category, per_group=per_group)
