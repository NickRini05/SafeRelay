# SafeRelay

SafeRelay helps IT support teams coordinate work across shifts. A technician can look up a colleague by specialty, send an encrypted message about a support ticket, and leave a handoff for the next shift.

## Features

- Search the technician directory by name, status, role, department, or specialty. Open a profile to see technician details.
- Create support groups, manage membership, and review group activity.
- Send and search messages, edit or delete your own messages, and track shift handoffs through acknowledgment.
- Review staffing and communication dashboards.

## Screenshots

### Technician directory

![Technician directory](docs/screenshots/technician-directory.webp)

### Staffing dashboard

![Staffing dashboard](docs/screenshots/staffing-dashboard.webp)

### Ticket conversation

![Ticket conversation](docs/screenshots/ticket-conversation.webp)

### Group dashboard

![Group dashboard](docs/screenshots/group-dashboard.webp)

## Team project

A student team developed SafeRelay for Virginia Tech’s BIT 4444 course. Nick Rini contributed to the technician directory and profile pages, including search filters and the Flask queries that retrieve technician records from MySQL.

## Local setup

The application uses Python, Flask, PyMySQL, and MySQL. Create an empty MySQL database named `saferelay`, then import the schema with `mysql -u YOUR_DB_USER -p saferelay < db/schema.sql`. The schema creates the application tables.

1. Create and activate a Python virtual environment, then run `python -m pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and enter the connection settings for your own SafeRelay database.
3. For a fresh local setup, generate a Flask session key with `python -c "import secrets; print(secrets.token_hex(32))"` and set it as `SECRET_KEY`. Generate a message encryption key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and set it as `MESSAGE_ENCRYPTION_KEY`. Keep the encryption key for as long as you need to read messages encrypted with it.
4. Generate a password hash for your first local account with `python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))"`. In MySQL, replace the placeholder with that hash and run the following statement.

   ```sql
   INSERT INTO technician (email, firstname, lastname, passwordhash, techrole)
   VALUES ('admin@example.com', 'Demo', 'Admin', 'PASTE_GENERATED_HASH_HERE', 'Admin');
   ```

5. Run `python run.py` and open http://127.0.0.1:5001.
