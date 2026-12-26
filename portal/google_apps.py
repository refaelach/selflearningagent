"""What an employee may do in each Google app: what goes through at once, what waits for a person, and what the person
sees. portal/google.py is the gate that holds to it."""
import io
import re
import zipfile

SERVERS = {"mail": "https://gmailmcp.googleapis.com/mcp/v1", "calendar": "https://calendarmcp.googleapis.com/mcp/v1",
           "drive": "https://drivemcp.googleapis.com/mcp/v1", "docs": "https://docsmcp.googleapis.com/mcp/v1",
           "sheets": "https://sheetsmcp.googleapis.com/mcp/v1", "slides": "https://slidesmcp.googleapis.com/mcp/v1",
           "tasks": "https://tasksmcp.googleapis.com/mcp/v1", "contacts": "https://people.googleapis.com/mcp/v1"}
SCOPE = "https://www.googleapis.com/auth/"
# `drive` is the one permission for files, documents, sheets and slides together. It would also allow deleting; the
# gate has no tool for that.
SCOPES = {"mail": ["gmail.modify"],
          "calendar": ["calendar.events", "calendar.calendarlist.readonly", "calendar.events.freebusy"],
          "drive": ["drive"], "docs": ["drive"], "sheets": ["drive"], "slides": ["drive"],
          "tasks": ["tasks"], "contacts": ["contacts.readonly", "directory.readonly"]}
CALLED = {"mail": "email", "calendar": "the calendar", "drive": "Drive", "docs": "Docs", "sheets": "Sheets", "slides": "Slides",
          "tasks": "Tasks", "contacts": "Contacts"}

# Goes through at once: it reads, or stays inside the person's own account.
FREE = {"mail": {"search_threads", "get_thread", "get_message", "list_labels", "list_drafts", "get_draft", "create_draft",
                 "update_draft"},
        "calendar": {"list_calendars", "list_events", "search_events", "get_event", "suggest_time"},
        "drive": {"search_files", "list_recent_files", "read_file_content", "get_file_metadata", "get_file_permissions",
                  "download_file_content", "create_file"},
        "docs": set(), "sheets": {"get_values", "get_spreadsheet"}, "slides": {"read_presentation"},
        "tasks": {"list_task_lists", "list_tasks", "get_task", "create_task", "update_task", "complete_task", "uncomplete_task"},
        "contacts": {"search_contacts", "search_directory_people"}}
# Waits for a person. Google's `reply` and `forward` are left out: they name a message by its number, so nobody
# could see on the page what would go out. send_message says it all, and can answer in the same thread.
ASK = {"mail": {"send_message"}, "calendar": {"create_event", "update_event", "delete_event", "respond_to_event"},
       "drive": {"share_file", "stop_sharing", "copy_file", "update_file"}, "docs": set(), "sheets": set(), "slides": set(), "tasks": set(), "contacts": set()}
# Changes inside a file. At once in a file the employee made and only the person here can open too; otherwise a person sees it first.
EDITS = {"docs": {"update_doc": "documentId"}, "slides": {"update_presentation": "presentationId"},
         "sheets": {"update_values": "spreadsheetId", "append_values": "spreadsheetId", "update_formulas": "spreadsheetId",
                    "update_spreadsheet": "spreadsheetId"}}
FILE = {tool: field for some in EDITS.values() for tool, field in some.items()}
# What a person can allow once and for all, and take back on the Tools page. Whatever is not named here only reads.
POWERS = {"send": {"send_message"}, "meet": {"create_event", "update_event", "respond_to_event"}, "cancel": {"delete_event"},
          "share": {"share_file", "stop_sharing"}, "change": {"copy_file", "update_file", *FILE},
          "tidy": {"arrange_emails", "change_label"}}        # and "speak": send_message from the address of the person (portal/google.py)
WHERE = {"read": ("mail", "drive"), "send": ("mail",), "speak": (), "tidy": ("mail",), "meet": ("calendar",), "cancel": ("calendar",), "share": ("drive",), "change": ("drive",),
         "bill": ("books",), "expense": ("books",), "post": ("books",),             # the company's books: portal/books.py
         "web": ("web",)}                                                                 # websites: portal/browser.py
# Shows what somebody wrote. The rest of FREE only looks up names and times.
READS = {"search_threads", "get_thread", "get_message", "read_file_content", "download_file_content", "get_values", "get_spreadsheet", "read_presentation", "save_attachments", "inbox_overview", "list_drafts", "get_draft"}
KNOWN = {app: FREE[app] | ASK[app] | set(EDITS.get(app, ())) for app in SERVERS}

# Only the fields a person can check on the page (no "send draft 17", no web page with something hidden in it), and for
# the rest only what is of use.
FIELDS = {"send_message": ("to", "cc", "bcc", "subject", "body", "replyThreadId"),
          "create_event": ("summary", "startTime", "endTime", "allDay", "timeZone", "attendees", "location", "description",
                           "addGoogleMeetUrl", "recurrenceData", "calendarId"),
          "update_event": ("eventId", "calendarId", "summary", "startTime", "endTime", "allDay", "timeZone", "addedAttendees",
                           "removedAttendeeEmails", "location", "description", "addGoogleMeetUrl"),
          "delete_event": ("eventId", "calendarId"),
          "respond_to_event": ("eventId", "calendarId", "responseStatus", "responseComment"),
          "search_files": ("query", "orderBy", "pageSize", "pageToken", "includeRichMetadata"),
          "list_recent_files": ("orderBy", "pageSize", "pageToken"), "get_file_metadata": ("fileId", "includeRichMetadata"),
          "create_file": ("title", "textContent", "contentMimeType", "disableConversionToGoogleType"),   # no folder: a new file is private
          "share_file": ("fileId", "emailAddress", "role"), "copy_file": ("fileId", "title"),
          "update_file": ("fileId", "title", "parentId"), "download_file_content": ("fileId", "exportMimeType"),
          "update_doc": ("documentId", "requests"), "update_presentation": ("presentationId", "requests"),
          "update_spreadsheet": ("spreadsheetId", "requests"), "get_spreadsheet": ("spreadsheetId", "ranges", "includeGridData"),
          "create_task": ("title", "description", "scheduledDate", "scheduledTime", "timeZone", "deadlineDate", "starred", "taskListId"),
          "update_task": ("taskId", "title", "description", "scheduledDate", "scheduledTime", "timeZone", "deadlineDate", "starred")}

# Google describes these in 20,000 to 40,000 letters each, or tells the employee to do what our page already does.
BATCH = "as in the {0} API's batchUpdate, which you know. Read the file first. "
ABOUT = {
    "update_doc": "Changes a Google Doc. `requests` is a list " + BATCH.format("Docs") + "In a file that others made or can open you can only "
                  "insert text, replace text and format it. For a new document use create_file, it is much easier.",
    "update_presentation": "Changes a Google Slides presentation. `requests` is a list " + BATCH.format("Slides") + "In a file "
                           "that others made or can open you can only insert text, replace text and format it.",
    "update_spreadsheet": "Changes the build of a Google Sheet that you made and only the person here can open too: tabs, columns, formats, charts. `requests` is a list "
                          + BATCH.format("Sheets") + "To write into cells use update_values, append_values or update_formulas.",
    "create_file": "Makes a new file in Google Drive. It is private until it is shared. For a Google Doc send textContent with "
                   "contentMimeType text/markdown (or text/html); for a Google Sheet send text/csv. An empty Doc, Sheet, presentation or "
                   "folder: only contentMimeType, such as application/vnd.google-apps.document.",
    "download_file_content": "Copies a file from Google Drive into your own folder, where you can work on it with your computer. "
                             "exportMimeType: for a Google Doc, Sheet or presentation, what to turn it into, such as "
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.",
    "save_attachments": "Saves the files that came with an email in your own folder, where you can open them, work with them, sign a PDF or send them on. "
                        "So you never ask people to send you a file that is in an email.",
    "search_contacts": "Looks for a person in the contacts: name, email, phone. More than one that fits: ask which.",
    "search_directory_people": "Looks for a colleague in the company's Google directory. More than one that fits: ask which.",
    "share_file": "Gives one person access to a file in Google Drive, by their email address. After that the file's link works for them. "
                  "role: reader, commenter or writer. A file can't be opened to everyone who has the link: that is never the way to make a "
                  "link work for someone.",
    "stop_sharing": "Takes away access to a file in Google Drive. who: the email address of the person, or anyoneWithLink when the file is "
                    "open to everyone who has the link."}
OPEN = "anyoneWithLink"
# Google's server has no tool for this one, so it is ours.
STOP = {"type": "object", "properties": {"fileId": {"type": "string"}, "who": {"type": "string"}}, "required": ["fileId", "who"]}
# Nor for this: its get_thread shows the names of the files on an email, and that is all.
TAKE = {"type": "object", "properties": {"threadId": {"type": "string", "description": "The conversation with the email in it, from search_threads or get_thread."},
                                         "names": {"type": "array", "items": {"type": "string"}, "description": "Only these files, by name. Left out: all of them."}}, "required": ["threadId"]}
SEEN = " The person here is shown this and has to press yes first; you don't ask for it yourself."
MAYBE = (" In a file that you made and that at most the person here can open too it is done at once. In any other file the person here is shown it and has "
         "to press yes first; you don't ask for it yourself.")

READABLE = {"insertText", "replaceAllText", "createParagraphBullets", "deleteParagraphBullets", "updateParagraphStyle", "updateTextStyle",
            "autoResizeDimensions", "updateBorders"}
TELLS = {"insertPerson", "insertComment", "addCommentReply", "updateCommentPost"}      # Google may write to whoever is named
FETCH = re.compile(r"\bIMPORT(XML|HTML|DATA|FEED|RANGE)\b|[=+][^\n]*\bIMAGE\s*[(,)]|<\s*(img|iframe|object|embed|link|style|base)\b"
                   r"|!\[[^\]]*\]\s*[(\[]|url\s*\(", re.I)
FORMULA = re.compile(r"\bIMPORT(XML|HTML|DATA|FEED|RANGE)\b|\b(IMAGE|WEBSERVICE)\s*\(", re.I)
ELSEWHERE = re.compile(r"<Relationship\b(?=[^>]*External)(?=[^>]*/(image|video|audio|media|oleObject|externalLink\w*|attachedTemplate|frame)\b)[^>]*>", re.I)


HERS = {"share_file": " With the person here, for a file that you made, it is done at once. For anyone else",
        "stop_sharing": " For a file that you made it is done at once. For any other file"}


def note(tool: str) -> str:
    if tool in HERS:
        text = HERS[tool] + " the person here is shown it and has to press yes first; you don't ask for it yourself."
    else:
        text = SEEN if any(tool in some for some in ASK.values()) else MAYBE if tool in FILE else ""
    return text and text + " If they allowed you to do this on your own, it is done at once."


def power_of(tool: str) -> str:
    return next((p for p, some in POWERS.items() if tool in some), "read")


def question(text: str, power: str) -> dict:
    """Google's own question, as a card. Its question about reading comes in English and with stars in it: the page asks that one in
    the person's language, with the same names on it."""
    names = re.findall(r'\*\*"(.+?)"\*\*', text)
    if power == "read" and "permission to read" in text and names:
        more = re.search(r"\band (\d+) more\b", text)
        return {"tool": "read", "lines": [["outside", ", ".join(f"“{n}”" for n in names) + (f" +{more[1]}" if more else "")]], "text": ""}
    return {"tool": "google", "lines": [], "text": text.replace("**", "")}


def reaches_out(v, name: str = "") -> bool:
    """Would Google fetch something from an address, or write to someone? Both can carry what is in the file to a stranger."""
    if isinstance(v, dict):
        return bool(TELLS & set(v)) or any(reaches_out(x, f) for f, x in v.items() if f != "link")
    if isinstance(v, list):
        return any(reaches_out(x, name) for x in v)
    if name == "includeFormulas":              # it could put such a formula together out of harmless pieces
        return v is True
    if name == "formulas" and isinstance(v, str):
        v = "=" + v
    return isinstance(v, str) and bool(FETCH.search(v) or name.lower().endswith(("url", "uri")))


def file_reaches_out(data: bytes) -> bool:
    """The same for a whole file, before Google turns it into one of its own."""
    if data[:2] != b"PK":
        return data[:4] != b"%PDF" and bool(FETCH.search(data.decode("utf-8", "ignore")) or FETCH.search(data.decode("utf-16", "ignore")))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 300_000_000:
                return True
            return any(FORMULA.search(x) or ELSEWHERE.search(x) for x in
                       (z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xml", ".rels"))))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, ValueError):
        return True


def readable(requests) -> bool:
    """Can a person see on the page all that these changes do?"""
    return all(isinstance(r, dict) and set(r) <= READABLE and "'link'" not in repr(r) and "searchByRegex" not in repr(r)
               for r in requests or [None])


def plain(v) -> str:
    """Any value as words a person can read, with nothing left out."""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, list):
        return ", ".join(map(plain, v))
    if isinstance(v, dict):
        return " ".join(plain(x) if f in ("email", "dateTime", "date", "timeZone") else f"{f}: {plain(x)}" for f, x in v.items())
    return str(v)


def spelled(requests: list) -> tuple:
    """-> (the texts that go in, what else is done)"""
    texts, more = [], []
    for r in requests:
        for kind, x in r.items():
            x = x if isinstance(x, dict) else {}
            if kind == "insertText":
                texts.append("+ " + str(x.get("text", "")).strip("\n"))
            elif kind == "replaceAllText":
                texts.append(f"{(x.get('containsText') or {}).get('text', '')} → {x.get('replaceText', '')}")
            else:
                more.append(re.sub(r"([A-Z])", r" \1", kind).lower())
    return "\n".join(texts), ", ".join(f"{m} ×{more.count(m)}" if more.count(m) > 1 else m for m in dict.fromkeys(more))


def card(tool: str, args: dict, about: dict = None) -> dict:
    """What the person sees before saying yes: everything that would go out, nothing left unsaid."""
    lines, text = [], ""
    for name, v in args.items():
        if v in (None, "", [], {}):
            continue
        if name in ("values", "formulas") and isinstance(v, list):
            text += "\n".join(" | ".join(map(plain, row)) if isinstance(row, list) else plain(row) for row in v)
        elif name == "requests":
            text, more = spelled(v)
            lines += [["also", more]] if more else []
        elif name in ("body", "description") and isinstance(v, str):
            text += ("\n\n" if text else "") + v
        elif name in ("files", "file"):
            lines.append([name, ", ".join(str(f).split("/")[-1] for f in (v if isinstance(v, list) else [v]))])        # where it is on the computer means nothing to people
        else:
            lines.append([name, plain(v)])
    return {"tool": tool, "lines": lines, "text": text, **({"about": about} if about else {})}
