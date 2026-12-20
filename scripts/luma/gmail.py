import re
import time

from . import accessibility as access, planner

INBOX = "https://mail.google.com/mail/"
POLITE = r"(?:(?:can|could|would|will) you )?(?:please )?"
OPEN = r"(?:open(?: up)?|launch|bring up|go to|pull up|navigate to) (?:my )?g\s?mail"
WRITE = r"(?:write|draft|compose|create|start|type|open)(?: me)? (?:a |an |the |my )?(?:new )?(?:e[ -]?mail|mail|draft)\b"
PREFIX = re.compile("^"+POLITE,re.I)
START = re.compile("^(?:"+OPEN+r"(?:[,. ]+(?:and (?:then )?|then )?)?)?("+WRITE+r"|(?:e-?mail|mail) (?=\S+@|\w+ (?:saying|about|that|asking|regarding)\b))",re.I)
ADDRESS = re.compile(r"(?<![\w.+-])[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
FIELD = re.compile(r"^(?:set (?:the )?)?(subject(?: line)?|body|message body|recipient|to|(?:add|append) to (?:the |my )?(?:e[ -]?mail|draft|message|body))(?: is| to)?[,: ]+(.+)",re.I|re.S)
SCHEMA = {"type":"object","additionalProperties":False,"required":["subject","body"],
          "properties":{"subject":{"type":"string"},"body":{"type":"string"}}}


def intent(query, followup=False):
    text = PREFIX.sub("",query.strip(),count=1)
    if re.fullmatch(OPEN+r"(?: in (?:zen|my browser))?[.!]*",text,re.I):
        return "inbox"
    if START.match(text) and not re.match(r"open (?:my )?(?:email|mail)\b(?! (?:draft|composer))",text,re.I):
        return "compose"
    if followup and FIELD.fullmatch(text):
        return "edit"
    return ""


def early(query):
    text = PREFIX.sub("",query.strip(),count=1)
    if "?" in text or re.search(r"\b(?:don't|not|never|instead|cancel|actually|wait|unless|if)\b",text,re.I):
        return ""
    if intent(query)=="compose" and not re.match(r"^(?:e-?mail|mail) ",text,re.I):
        return "compose"
    if re.fullmatch(OPEN+r"[.!]*",text,re.I):
        return "inbox"
    return ""


def literal_address(text):
    text = re.sub(r"\s+(?:at(?: the rate)?|@)\s+", "@",text,flags=re.I)
    text = re.sub(r"\s+dot\s+", ".",text,flags=re.I)
    address = re.sub(r"^to\s+", "",text.strip(" .,!"),flags=re.I)
    return address if ADDRESS.fullmatch(address) else ""


def fields(query, kind, use_codex):
    text = PREFIX.sub("",query.strip(),count=1)
    if kind=="edit":
        match = FIELD.fullmatch(text)
        label,value=match[1].lower(),match[2].strip()
        if label in {"to","recipient"}:
            if not (address:=literal_address(value)):
                raise ValueError("Say the full email address.")
            return {"to":address}
        return {"subject" if label.startswith("subject") else "body":value}
    tail = START.sub("",text,count=1).lstrip(" ,.:!")
    tail = re.sub(r"^(?:in|on) g\s?mail\b[ ,:]*", "", tail,flags=re.I)
    if not tail.rstrip(".!") or tail.rstrip(".!").casefold() in {"in gmail","on gmail","for me","as i say","as i dictate","as i speak","as i said"}:
        return {}
    marker = re.search(r"\b(?:saying|and say|that (?:says|reads)|with (?:the )?(?:message|body)|body(?: is)?|message body|as follows)\b[ ,:]+",tail,re.I)
    header = tail[:marker.start()] if marker else tail
    subject = re.search(r"\b(?:with (?:the )?)?subject(?: line)?(?: is)?[ ,:]+(.+)",header,re.I)
    destination = re.sub(r"\s+and$", "", (header[:subject.start()] if subject else header).strip(" ,.!"), flags=re.I)
    request = re.search(r"\b(?:asking|telling|explaining|informing|about|regarding)\b(?![@.])",destination,re.I)
    recipient = literal_address(destination[:request.start()] if request else destination)
    only_recipient = not request and (recipient or re.fullmatch(r"to [\w’-]+(?: [\w’-]+)?",destination,re.I))
    result = {}
    if recipient:
        result["to"]=recipient
    if subject:
        result["subject"]=re.sub(r"(?:\s+and)?[, .]*$","",subject[1].strip()).strip(' "“”')
    if marker:
        result["body"]=tail[marker.end():].strip(' "“”')
    elif not only_recipient and (not subject or request):
        if not use_codex:
            raise ValueError("Say “body” followed by your exact message.")
        draft = planner.request("Write only the requested email draft. Keep exact dictation verbatim. "
            "Respect the requested language. Never infer addresses, make promises, add signatures, invent "
            "facts or send anything. Return empty strings for unspecified content. For instructions to "
            "compose prose, write a short natural subject and body. The user said:\n"+query,SCHEMA)
        for name in ("subject","body"):
            value = draft.get(name)
            if not isinstance(value,str) or len(value)>6000:
                raise ValueError("Invalid draft. Try literal dictation.")
            if value.strip() and name not in result:
                result[name]=value.strip()
    return {k:v for k,v in result.items() if v}


def locate(doc):
    a = access.api()
    controls = {}
    for node in access.walk(doc,mail=True):
        if node.get_role()==a.Role.PUSH_BUTTON and (node.get_name() or "").casefold()=="compose":
            if "compose" in controls:
                raise ValueError("Multiple Compose buttons. Open one inbox.")
            controls["compose"]=node
            continue
        if node.get_role() not in {a.Role.ENTRY,a.Role.TEXT,a.Role.PARAGRAPH,a.Role.COMBO_BOX,a.Role.SECTION}:
            continue
        if not access.editable(node,a):
            continue
        label = (node.get_name() or "").casefold().strip(" :")
        field = {"to recipients":"to","to":"to","recipients":"to","subject":"subject",
                 "subject line":"subject","message body":"body","email body":"body"}.get(label)
        if field:
            if field in controls:
                raise ValueError("Several drafts are open. Focus one draft.")
            controls[field]=node
    return controls


def current():
    target = access.focused()
    doc = access.document(access.frame(target))
    if not access.gmail(doc):
        raise ValueError("Focus Gmail in your browser.")
    return target,doc


def check_document(target, doc, guard):
    guard()
    active,current_doc = current()
    if (any(active[k]!=target[k] for k in ("pid","address","stableId","class")) or
            access.identity(doc)!=access.identity(current_doc)):
        raise ValueError("Gmail tab changed. Stopped.")


def compose(guard, previous):
    deadline = time.monotonic()+10
    opened = None
    while True:
        try:
            target,doc = current()
        except ValueError:
            if previous or opened or time.monotonic()>=deadline:
                raise ValueError("Focus Gmail and sign in, then retry.") from None
        else:
            if opened and access.identity(doc)!=opened:
                raise ValueError("Gmail tab changed. Stopped.")
            nodes = locate(doc)
            if "body" in nodes:
                token = access.identity(nodes["body"])
                if previous and token!=previous:
                    raise ValueError("Draft changed. Kept it untouched.")
                if not previous and not opened:
                    raise ValueError("An existing draft is open. Close it first.")
                return target,doc,nodes,token
            if previous:
                raise ValueError("Draft closed. Nothing entered.")
            if not opened and ("subject" in nodes or "to" in nodes):
                raise ValueError("An existing draft is open. Close it first.")
            if not opened and "compose" in nodes:
                opened = access.identity(doc)
                access.click(nodes["compose"],lambda:check_document(target,doc,guard))
        if time.monotonic()>=deadline:
            raise ValueError("Couldn’t open a new draft. Check Gmail and accessibility.")
        time.sleep(.15)


def run(query, kind, context, launch, guard, use_codex):
    previous = context.get("draft","") if kind=="edit" else ""
    if kind=="edit" and not previous:
        raise ValueError("Start a new draft first.")
    if not previous and not context.get("prepared") and not (kind=="compose" and context.get("inbox")):
        launch(INBOX)
    if kind=="inbox":
        return "Gmail requested", {"inbox":True}
    target,doc,nodes,token = compose(guard,previous)

    def check():
        check_document(target,doc,guard)
        if not access.visible(nodes["body"],access.api()):
            raise ValueError("Draft closed. Stopped.")

    check()
    values = fields(query,kind,use_codex)
    for field,value in values.items():
        if field not in nodes:
            raise ValueError("No editable "+field+" field. Check Gmail.")
        if access.text(nodes[field]) and not (previous and field=="body"):
            raise ValueError("Existing text in "+field+". Kept it unchanged.")
        if field=="to" and not ADDRESS.fullmatch(value):
            raise ValueError("Say a single email address.")
    for field in ("to","subject","body"):
        if field in values:
            access.write(nodes[field],values[field],check,append=bool(previous and field=="body"))
    reply = "Draft filled · Check Gmail" if values else "Ready · Say “body” and dictate"
    if "body" in values and "to" not in values and not previous:
        reply="Draft filled · Check recipient"
    return reply, {"draft":token}
