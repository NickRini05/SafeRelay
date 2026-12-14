from dotenv import load_dotenv
load_dotenv()                          # reads the settings in the .env file

from flask import Flask, session

app = Flask(__name__)
app.config.from_object("app.config")
if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing. Check your .env file.")


@app.context_processor
def inject_role():
    # Templates use this to show create/edit/archive buttons only to admins and shift leads
    return {"can_manage": session.get("techrole") in ("admin", "shiftlead")}


# One file per module
from app import technicians, groups, messages
