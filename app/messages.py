# -*- encoding: utf-8 -*-
"""
SafeRelay - Messaging and Shift Handoffs
Messages and handoffs now use the technician who is signed in.
"""

import os

from cryptography.fernet import Fernet, InvalidToken
from flask import render_template, request, redirect, url_for, session

from app import app
from app.db import getConnection


def me():
    """Email of the signed-in technician."""
    return session['email']


# Encryption helpers
def get_cipher():
    key = os.environ.get("MESSAGE_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "MESSAGE_ENCRYPTION_KEY is missing. Paste the team's shared key into the .env file."
        )
    return Fernet(key.encode())


def encrypt_message(text):
    return get_cipher().encrypt(text.encode("utf-8")).decode("utf-8")


def decrypt_message(text):
    try:
        return get_cipher().decrypt(text.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return "[Unable to decrypt message]"


OPEN_TICKETS = "t.ticketstatus NOT IN ('Closed', 'Resolved')"

TICKET_GROUP_JOIN = """
    LEFT JOIN supportgroup g ON g.groupid = t.groupid AND g.groupstatus = 'Active'
    LEFT JOIN groupmember gm ON gm.groupid = g.groupid
        AND gm.email = %s AND gm.memberstatus = 'Active'
"""
MESSAGE_ACCESS_JOIN = """
    LEFT JOIN ticket t ON t.ticketid = m.ticketid
""" + TICKET_GROUP_JOIN + """
    LEFT JOIN supportgroup mg ON mg.groupid = m.groupid AND mg.groupstatus = 'Active'
    LEFT JOIN groupmember mm ON mm.groupid = mg.groupid
        AND mm.email = %s AND mm.memberstatus = 'Active'
"""
MESSAGE_ACCESS = """
    (t.groupid IS NULL OR gm.groupid IS NOT NULL)
    AND (m.groupid IS NULL OR mm.groupid IS NOT NULL)
    AND (
        (m.receiveremail IS NOT NULL AND (m.senderemail = %s OR m.receiveremail = %s))
        OR (m.receiveremail IS NULL AND (
            gm.groupid IS NOT NULL OR mm.groupid IS NOT NULL OR t.assignedemail = %s
            OR (m.ticketid IS NULL AND m.senderemail = %s)
        ))
    )
"""


def message_access_params():
    return (me(), me(), me(), me(), me(), me())


def open_tickets(cursor, mine_only=False):
    """Tickets people can message about (or, for handoffs, tickets assigned to me or unassigned)."""
    sql = "SELECT t.ticketid, t.tickettitle FROM ticket t " + TICKET_GROUP_JOIN
    if mine_only:
        access = """
            (t.groupid IS NULL OR gm.groupid IS NOT NULL)
            AND (t.assignedemail = %s OR t.assignedemail IS NULL)
        """
    else:
        access = """
            gm.groupid IS NOT NULL OR (t.groupid IS NULL AND t.assignedemail = %s)
        """
    cursor.execute(sql + f" WHERE {OPEN_TICKETS} AND ({access}) ORDER BY t.ticketid",
                   (me(), me()))
    return cursor.fetchall()


# SEND AND DISPLAY MESSAGES
@app.route('/conversation', methods=['GET', 'POST'])
def conversation():
    db = getConnection()
    try:
        with db.cursor() as cursor:
            tickets = open_tickets(cursor)
            valid_ids = [t['ticketid'] for t in tickets]

            if request.method == 'POST':
                ticketid = request.form.get('ticketid', '').strip()
                confidentiality = request.form.get('confidentiality', '').strip()
                messagebody = request.form.get('messagebody', '').strip()

                if not ticketid.isdigit() or int(ticketid) not in valid_ids:
                    return "Please choose an open ticket.", 400
                if confidentiality not in ['Internal', 'Confidential', 'Restricted']:
                    return "Invalid confidentiality.", 400
                if not messagebody or len(messagebody) > 5000:
                    return "Message must contain 1-5000 characters.", 400

                cursor.execute(
                    """
                    INSERT INTO message (senderemail, groupid, ticketid, messagebody, confidentiality, messagestatus)
                    SELECT %s, t.groupid, t.ticketid, %s, %s, 'Sent'
                    FROM ticket t
                    """ + TICKET_GROUP_JOIN + f"""
                    WHERE t.ticketid = %s AND {OPEN_TICKETS}
                      AND (gm.groupid IS NOT NULL OR (t.groupid IS NULL AND t.assignedemail = %s))
                    """, (me(), encrypt_message(messagebody), confidentiality, me(), int(ticketid), me()))
                if cursor.rowcount == 0:
                    db.rollback()
                    return "Please choose an open ticket you can access.", 400
                db.commit()
                return redirect(url_for('conversation', ticketid=ticketid))

            chosen = request.args.get('ticketid', '')
            ticketid = int(chosen) if chosen.isdigit() and int(chosen) in valid_ids else (valid_ids[0] if valid_ids else None)

            messages = []
            if ticketid is not None:
                cursor.execute(
                    """
                    SELECT m.messageid, m.senderemail, m.ticketid, m.messagebody, m.confidentiality,
                           m.messagestatus, m.sentat, m.lasteditedat
                    FROM message m
                    """ + MESSAGE_ACCESS_JOIN + """
                    WHERE m.messagestatus = 'Sent' AND
                    """ + MESSAGE_ACCESS + """
                      AND m.ticketid = %s
                    ORDER BY m.sentat ASC, m.messageid ASC
                    """, message_access_params() + (ticketid,))
                messages = cursor.fetchall()

            # the support groups this technician belongs to (links the messaging and group modules)
            cursor.execute(
                """
                SELECT g.groupid, g.groupname
                FROM supportgroup g JOIN groupmember m ON m.groupid = g.groupid
                WHERE m.email = %s AND m.memberstatus = 'Active' AND g.groupstatus = 'Active'
                ORDER BY g.groupname
                """, (me(),))
            my_groups = cursor.fetchall()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    for message in messages:
        message["plaintext"] = decrypt_message(message["messagebody"])

    return render_template('conversation.html', messages=messages, tickets=tickets,
                           ticketid=ticketid, my_groups=my_groups)


# EDIT MESSAGE (only your own)
@app.route('/messages/<int:message_id>/edit', methods=['POST'])
def edit_message(message_id):
    new_message = request.form.get('messagebody', '').strip()
    if not new_message or len(new_message) > 5000:
        return "Message must contain 1-5000 characters.", 400

    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT m.ticketid FROM message m " + MESSAGE_ACCESS_JOIN
                + " WHERE " + MESSAGE_ACCESS
                + " AND m.messageid = %s AND m.senderemail = %s AND m.messagestatus = 'Sent'",
                message_access_params() + (message_id, me()))
            row = cursor.fetchone()
            if not row:
                return "Message not found.", 404
            cursor.execute(
                """
                UPDATE message SET messagebody = %s, lasteditedat = NOW()
                WHERE messageid = %s AND senderemail = %s AND messagestatus = %s
                """, (encrypt_message(new_message), message_id, me(), "Sent"))
            updated = cursor.rowcount
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    if updated == 0:
        return "Message not found.", 404
    return redirect(url_for('conversation', ticketid=row['ticketid']))


# SOFT-DELETE MESSAGE (only your own)
@app.route('/messages/<int:message_id>/delete', methods=['POST'])
def delete_message(message_id):
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT m.ticketid FROM message m " + MESSAGE_ACCESS_JOIN
                + " WHERE " + MESSAGE_ACCESS
                + " AND m.messageid = %s AND m.senderemail = %s AND m.messagestatus = 'Sent'",
                message_access_params() + (message_id, me()))
            row = cursor.fetchone()
            if not row:
                return "Message not found.", 404
            cursor.execute(
                """
                UPDATE message SET messagestatus = %s
                WHERE messageid = %s AND senderemail = %s AND messagestatus = %s
                """, ("Deleted", message_id, me(), "Sent"))
            deleted = cursor.rowcount
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    if deleted == 0:
        return "Message not found.", 404
    return redirect(url_for('conversation', ticketid=row['ticketid']))


# MESSAGE SEARCH
@app.route('/message-search', methods=['GET'])
def message_search():
    search_text = request.args.get('q', '').strip()
    confidentiality = request.args.get('confidentiality', '').strip()

    if len(search_text) > 200:
        return "Search is too long.", 400
    if confidentiality not in ['', 'Internal', 'Confidential', 'Restricted']:
        return "Invalid confidentiality filter.", 400

    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                """
                SELECT m.messageid, m.senderemail, m.ticketid, m.messagebody,
                       m.confidentiality, m.sentat, m.lasteditedat
                FROM message m
                """ + MESSAGE_ACCESS_JOIN + """
                WHERE m.messagestatus = 'Sent' AND
                """ + MESSAGE_ACCESS + """
                ORDER BY m.sentat DESC, m.messageid DESC
                LIMIT 500
                """, message_access_params())
            messages = cursor.fetchall()
    finally:
        db.close()

    results = []
    for message in messages:
        plaintext = decrypt_message(message["messagebody"])
        if plaintext == "[Unable to decrypt message]":
            continue
        message["plaintext"] = plaintext
        text_matches = (not search_text
                        or search_text.lower() in plaintext.lower()
                        or search_text.lower() in message["senderemail"].lower())
        level_matches = (not confidentiality or message["confidentiality"] == confidentiality)
        if text_matches and level_matches:
            results.append(message)

    return render_template('message-search.html', messages=results, search_text=search_text,
                           selected_confidentiality=confidentiality)


# CREATE SHIFT HANDOFF (from the signed-in technician)
@app.route('/handoff-create', methods=['GET', 'POST'])
def handoff_create():
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT email, firstname, lastname FROM technician "
                "WHERE accountstatus = 'Active' AND email <> %s ORDER BY lastname, firstname", (me(),))
            receivers = cursor.fetchall()
            tickets = open_tickets(cursor, mine_only=True)

            if request.method == 'POST':
                ticketid = request.form.get('ticketid', '').strip()
                toemail = request.form.get('toemail', '').strip()
                handoffnotes = request.form.get('handoffnotes', '').strip()
                itemnotes = request.form.get('itemnotes', '').strip()

                if not ticketid.isdigit() or int(ticketid) not in [t['ticketid'] for t in tickets]:
                    return "Please choose one of your open tickets.", 400
                if toemail not in [r['email'] for r in receivers]:
                    return "Please choose an active technician.", 400
                if not handoffnotes or len(handoffnotes) > 500:
                    return "Handoff notes must contain 1-500 characters.", 400
                if len(itemnotes) > 300:
                    return "Ticket notes cannot exceed 300 characters.", 400

                cursor.execute(
                    "INSERT INTO handoff (fromemail, toemail, handoffnotes, handoffstatus) VALUES (%s, %s, %s, %s)",
                    (me(), toemail, handoffnotes, "Pending"))
                handoff_id = cursor.lastrowid
                cursor.execute(
                    "INSERT INTO handoffitem (handoffid, ticketid, itemnotes) VALUES (%s, %s, %s)",
                    (handoff_id, int(ticketid), itemnotes))
                db.commit()
                return redirect(url_for('handoff_inbox', created=1))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    return render_template('handoff-create.html', receivers=receivers, tickets=tickets)


# HANDOFF INBOX (handoffs sent to the signed-in technician)
@app.route('/handoff-inbox', methods=['GET'])
def handoff_inbox():
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                """
                SELECT h.handoffid, h.fromemail, h.toemail, h.handoffnotes, h.handoffstatus,
                       h.createdat, h.acknowledgedat, hi.ticketid, hi.itemnotes, t.tickettitle
                FROM handoff h
                LEFT JOIN handoffitem hi ON h.handoffid = hi.handoffid
                LEFT JOIN ticket t ON hi.ticketid = t.ticketid
                WHERE h.toemail = %s
                ORDER BY h.createdat DESC, h.handoffid DESC
                """, (me(),))
            rows = cursor.fetchall()
    finally:
        db.close()

    handoff_map = {}
    for row in rows:
        handoff_id = row["handoffid"]
        if handoff_id not in handoff_map:
            handoff_map[handoff_id] = {
                "handoffid": handoff_id, "fromemail": row["fromemail"], "toemail": row["toemail"],
                "handoffnotes": row["handoffnotes"], "handoffstatus": row["handoffstatus"],
                "createdat": row["createdat"], "acknowledgedat": row["acknowledgedat"], "tickets": []}
        if row["ticketid"] is not None:
            handoff_map[handoff_id]["tickets"].append({
                "ticketid": row["ticketid"], "tickettitle": row["tickettitle"], "itemnotes": row["itemnotes"]})

    return render_template('handoff-inbox.html', handoffs=list(handoff_map.values()),
                           created=request.args.get('created') == '1',
                           acknowledged=request.args.get('acknowledged') == '1')


# ACKNOWLEDGE HANDOFF
@app.route('/handoff/<int:handoff_id>/acknowledge', methods=['POST'])
def acknowledge_handoff(handoff_id):
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                """
                UPDATE handoff SET handoffstatus = %s, acknowledgedat = NOW()
                WHERE handoffid = %s AND toemail = %s AND handoffstatus = %s
                """, ("Acknowledged", handoff_id, me(), "Pending"))
            if cursor.rowcount == 0:
                db.rollback()
                return "Pending handoff not found.", 404

            cursor.execute(
                """
                SELECT hi.ticketid, h.fromemail
                FROM handoffitem hi JOIN handoff h ON h.handoffid = hi.handoffid
                WHERE hi.handoffid = %s
                ORDER BY hi.ticketid
                """, (handoff_id,))
            tickets = cursor.fetchall()
            if not tickets:
                db.rollback()
                return "This handoff has no tickets to transfer.", 409

            for ticket in tickets:
                cursor.execute(
                    """
                    UPDATE ticket SET assignedemail = %s
                    WHERE ticketid = %s AND ticketstatus NOT IN ('Closed', 'Resolved')
                      AND (assignedemail = %s OR assignedemail IS NULL)
                    """, (me(), ticket['ticketid'], ticket['fromemail']))
                if cursor.rowcount != 1:
                    db.rollback()
                    return "A ticket was closed or reassigned. Ask the sender to review the handoff.", 409
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return redirect(url_for('handoff_inbox', acknowledged=1))


# COMMUNICATION DASHBOARD (the signed-in technician's own activity)
@app.route('/communication-dashboard')
def communication_dashboard():
    db = getConnection()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                """
                SELECT DATE(sentat) AS message_day, COUNT(*) AS total
                FROM message
                WHERE senderemail = %s AND messagestatus = 'Sent'
                GROUP BY DATE(sentat)
                ORDER BY message_day DESC
                LIMIT 14
                """, (me(),))
            daily_rows = cursor.fetchall()

            cursor.execute(
                "SELECT messagestatus, COUNT(*) AS total FROM message WHERE senderemail = %s GROUP BY messagestatus",
                (me(),))
            message_rows = cursor.fetchall()

            cursor.execute(
                "SELECT handoffstatus, COUNT(*) AS total FROM handoff WHERE fromemail = %s GROUP BY handoffstatus",
                (me(),))
            handoff_rows = cursor.fetchall()
    finally:
        db.close()

    daily_data = [{"label": str(r["message_day"]), "value": str(r["total"])} for r in reversed(daily_rows)]
    message_counts = {r["messagestatus"]: int(r["total"]) for r in message_rows}
    handoff_counts = {r["handoffstatus"]: int(r["total"]) for r in handoff_rows}
    handoff_data = [{"label": status, "value": str(total)} for status, total in handoff_counts.items()]

    return render_template('communication-dashboard.html', daily_data=daily_data, handoff_data=handoff_data,
                           sent_count=message_counts.get("Sent", 0), deleted_count=message_counts.get("Deleted", 0),
                           pending_count=handoff_counts.get("Pending", 0),
                           acknowledged_count=handoff_counts.get("Acknowledged", 0),
                           total_handoffs=sum(handoff_counts.values()))
