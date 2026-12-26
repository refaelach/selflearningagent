"""One SQLite file. Every read and write of an employee's things names the company it belongs to.

A room is one conversation with an employee: the id of a person is their private one, on the page and on their phone; "group:<chat>" is a WhatsApp group,
"guest:<chat>" somebody from outside who writes to the employee on WhatsApp."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
create table if not exists accounts(
  id text primary key, company text not null, email text not null unique, password text not null, created real,
  about text not null default '{}', model text not null default '', shared text not null default '[]');
create table if not exists ours(name text primary key, value text not null);
create table if not exists logins(token text primary key, account text not null references accounts(id), expires real, person text not null default '');
create table if not exists people(
  id text primary key, account text not null references accounts(id), name text not null default '', email text not null unique, password text not null, created real, role text not null default 'admin', phone text not null default '');
create table if not exists invites(
  id text primary key, account text not null references accounts(id), name text not null, email text not null, word text not null, expires real, created real, role text not null default 'admin', phone text not null default '', unique(account, email));
create table if not exists employees(
  id text primary key, account text not null references accounts(id), status text not null, answers text not null,
  profile text not null default '{}', knowledge text not null default '[]', skills text not null default '[]',
  session integer not null default 1, nights_on integer not null default 1, slept_to integer not null default 0,
  error text not null default '', created real, strangers text not null default '1');
create table if not exists messages(
  id integer primary key autoincrement, employee text not null references employees(id), who text not null,
  text text not null, status text not null default 'done', channel text not null default 'web',
  did text not null default '[]', files text not null default '[]', created real, writer text not null default '', room text not null default '',
  wa text not null default '', mark text not null default '');
create table if not exists waiting(
  id integer primary key autoincrement, employee text not null, text text not null, channel text not null, created real, writer text not null default '', room text not null default '',
  person text not null default '');
create table if not exists nights(
  id integer primary key autoincrement, employee text not null references employees(id), status text not null,
  report text not null default '{}', before text not null default '{}', started real, ended real);
create table if not exists usage(
  employee text not null, kind text not null, tokens_in integer, tokens_out integer, created real);
create table if not exists connections(
  employee text primary key references employees(id), email text not null, can text not null, secret text not null,
  status text not null default 'on', created real);
create table if not exists inbox(
  employee text primary key, place text not null default '', seen real, day text not null default '', turns integer not null default 0);
create table if not exists looked_back(employee text primary key, upto integer not null, at real not null);
create table if not exists made(employee text not null, file text not null, primary key(employee, file));
create table if not exists allowed(
  employee text not null, power text not null, how text not null, at real not null, primary key(employee, power));
create table if not exists asks(
  id integer primary key autoincrement, employee text not null, message integer not null, what text not null,
  status text not null default 'open', created real, answered real);
create table if not exists planned(
  id integer primary key autoincrement, employee text not null, text text not null, job integer not null, at text not null,
  repeat text not null, days text not null default '[]', email integer not null, due real not null, running integer not null default 0, created real,
  room text not null default '');
create table if not exists folders(
  id text primary key, account text not null, owner text not null, name text not null, was text not null, created real);
create table if not exists opens(folder text not null, employee text not null, how text not null, primary key(folder, employee));
create table if not exists phones(
  employee text not null, person text not null, line text not null, chat text not null, phone text not null, asking integer not null default 0,
  asked real not null default 0, owes integer not null default 0, trouble text not null default '', created real, primary key(employee, person), unique(line, chat));
create table if not exists lines(
  id text primary key, number text not null, url text not null, sealed text not null default '', word text not null default '',
  employee text not null default '', created real, own text not null default '', account text not null default '');
create table if not exists hushed(line text not null, chat text not null, until real not null, primary key(line, chat));
create table if not exists seen(person text not null, employee text not null, room text not null, last integer not null, primary key(person, employee, room));
create table if not exists links(
  id text primary key, word text not null, kind text not null, person text not null default '', company text not null default '', name text not null default '', email text not null default '',
  expires real, created real);
create table if not exists owners(id text primary key, name text not null, email text not null unique, password text not null, created real);
create table if not exists owner_logins(token text primary key, owner text not null, expires real);
create table if not exists house_log(id integer primary key autoincrement, account text not null, at real not null, who text not null, act text not null, whom text not null default '');
create table if not exists shown(person text not null, employee text not null, since integer not null, primary key(person, employee));
create table if not exists circles(line text not null, chat text not null, employee text not null, created real, person text not null default '', name text not null default '',
  kind text not null default 'group', phone text not null default '', primary key(line, chat));
create table if not exists kept(line text not null, seq integer not null, employee text not null, name text not null, primary key(line, seq));
create table if not exists came(line text not null, seq integer not null, chat text not null, message text not null, at real not null, done integer not null default 0,
  primary key(line, seq));
create table if not exists going(
  id integer primary key autoincrement, line text not null, chat text not null, employee text not null, text text not null, file text not null, ask integer not null,
  key text not null, due real not null, created real not null);
create table if not exists signatures(owner text primary key, sealed text not null, at real not null);
create table if not exists sites(employee text not null, site text not null, sealed text not null, cookies text not null default '', at real not null, used real not null default 0,
  primary key(employee, site));
create table if not exists signed(
  id integer primary key autoincrement, account text not null, employee text not null, person text not null, file text not null, at real not null, was text not null, became text not null);
create table if not exists news(id integer primary key autoincrement, employee text not null, text text not null, room text not null default '');
create table if not exists judged(employee text not null, line text not null, ok integer not null, primary key(employee, line));
create index if not exists messages_by on messages(employee, id);
create index if not exists nights_by on nights(employee, id);
"""
TITLE = 80                              # letters of what somebody does at the company
JSON_COLUMNS = {"about", "website", "answers", "profile", "knowledge", "did", "files", "report", "before", "shared", "skills", "can", "their_can", "what", "days", "goes"}


def _row(r) -> dict:
    return {k: json.loads(r[k]) if k in JSON_COLUMNS and r[k] is not None else r[k] for k in r.keys()}


def _hash(password: str, salt: bytes = None) -> str:
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()


def introduced(you: str) -> tuple:
    """The answer to "What's your name, and what do you do at the company?" -> (the name, the rest of it: what they do)."""
    you = " ".join(re.sub(r"[\[\]<>]", " ", re.sub(r"^(?:hi|hello|היי|שלום)?[\s,]*(?:i'm|i am|my name is|אני|שמי|קוראים לי)\s+", "", str(you or "").strip(), flags=re.I)).split())
    name = re.split(r"[,.;:()]|\s[-–—]\s", you)[0].split()
    if len(name) > 3:                                  # a whole sentence without a comma
        name = name[:2]
    name = " ".join(name)
    return name[:40], you[len(name):].strip(" ,.;:-–—")[:TITLE]


def called(you: str) -> str:
    return introduced(you)[0]


def chat_of(room: str) -> str:
    """The WhatsApp chat behind a group or somebody from outside; "" for a person's own conversation."""
    return room.partition(":")[2] if room.startswith(("group:", "guest:")) else ""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock, self._db:
            self._db.execute("pragma journal_mode=wal")
            if (old := [c["name"] for c in self._db.execute("pragma table_info(phones)")]) and "person" not in old:        # from when an employee had one phone
                self._db.execute("alter table phones rename to one_phone")
            seen = self._db.execute("select 1 from sqlite_master where name='seen'").fetchone()
            shown = self._db.execute("select 1 from sqlite_master where name='shown'").fetchone()
            self._db.executescript(SCHEMA)
            for table, column, empty in (("accounts", "about", "{}"), ("accounts", "price", ""), ("usage", "counted", "0"), ("accounts", "website", "{}"), ("accounts", "paused", ""), ("accounts", "test", ""), ("accounts", "model", ""),
                                         ("connections", "person", ""), ("connections", "tells", ""), ("accounts", "boss", ""), ("accounts", "shared", "[]"), ("employees", "skills", "[]"), ("lines", "account", ""),
                                         ("messages", "files", "[]"), ("asks", "call", ""), ("made", "name", ""), ("made", "link", ""),
                                         ("logins", "person", ""), ("messages", "writer", ""), ("waiting", "writer", ""), ("messages", "room", ""), ("waiting", "room", ""),
                                         ("waiting", "person", ""), ("planned", "room", ""), ("planned", "goes", "[]"), ("circles", "person", ""), ("circles", "name", ""), ("circles", "kind", "group"), ("circles", "phone", ""), ("employees", "strangers", "1"), ("news", "room", ""), ("lines", "own", ""), ("lines", "ref", ""), ("people", "role", "admin"),
                                         ("invites", "role", "admin"), ("people", "phone", ""), ("people", "title", ""), ("invites", "phone", ""), ("messages", "wa", ""), ("messages", "mark", ""), ("waiting", "wa", ""), ("going", "react", ""), ("going", "message", "0")):
                if column not in [c["name"] for c in self._db.execute(f"pragma table_info({table})")]:
                    self._db.execute(f"alter table {table} add column {column} text not null default '{empty}'")
            self._db.execute("update lines set account=(select account from employees where id=employee) where account='' and exists(select 1 from employees where id=employee)")
            # Whoever opened a company is its first person, under the company's own id. So were all those from before there were more.
            self._db.execute("insert or ignore into people(id,account,email,password,created) select id,id,email,password,created from accounts")
            # The name of that person used to stand in what the company told about itself. It belongs to them, on the Users page.
            for a in self._db.execute("select a.id, a.about from accounts a join people p on p.id=a.id where p.name='' and a.about like '%\"you\"%'").fetchall():
                self._db.execute("update people set name=?, title=? where id=?", (*introduced(json.loads(a["about"]).get("you")), a["id"]))
            self._db.execute("update logins set person=account where person=''")
            # So was everything that was said, apart from the groups: each of those is a conversation of its own.
            whose = "(select account from employees where id=employee)"
            for table in ("messages", "waiting"):
                self._db.execute(f"update {table} set room=case when channel like 'group:%' then channel else coalesce({whose},'') end where room=''")
            self._db.execute(f"update planned set room=coalesce({whose},'') where room=''")
            if not seen:                               # nothing from before this was kept is new
                self._db.execute("insert into seen select p.id,m.employee,m.room,max(m.id) from messages m join employees e on e.id=m.employee join people p on p.account=e.account group by p.id,m.employee,m.room")
            if not shown:                              # admins were told that no other admin reads their chats: what they wrote until now stays so
                self._db.execute("insert into shown select p.id,m.employee,max(m.id) from messages m join people p on p.id=m.room where p.role='admin' group by p.id,m.employee")
            self._db.execute("update people set phone=(select p.phone from phones p where p.person=people.id and p.phone!='' limit 1) where phone='' and exists(select 1 from phones p where p.person=people.id and p.phone!='')")
            if self._db.execute("select 1 from sqlite_master where name='one_phone'").fetchone():
                self._db.execute(f"insert into phones select employee,{whose},line,chat,phone,asking,asked,owes,trouble,created from one_phone")
                self._db.execute("drop table one_phone")
        os.chmod(path, 0o600)

    def _all(self, sql: str, *args) -> list:
        with self._lock:
            return [_row(r) for r in self._db.execute(sql, args).fetchall()]

    def _one(self, sql: str, *args):
        return next(iter(self._all(sql, *args)), None)

    def _do(self, sql: str, *args) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, args)

    @contextmanager
    def change(self):
        """The database itself, for a part of the portal that keeps tables of its own (portal/costs.py). All of what is done with it is written, or nothing."""
        with self._lock, self._db:
            yield self._db

    def ask_all(self, sql: str, *args) -> list:
        return self._all(sql, *args)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- companies and logins ----

    def sign_up(self, company: str, email: str, password: str, name: str = "") -> str:
        aid, now, secret = secrets.token_hex(8), time.time(), _hash(password)
        try:
            with self._lock, self._db:
                self._db.execute("insert into accounts(id,company,email,password,created) values(?,?,?,?,?)", (aid, company, email.lower(), secret, now))
                self._db.execute("insert into people(id,account,name,email,password,created) values(?,?,?,?,?,?)", (aid, aid, name, email.lower(), secret, now))       # an admin
        except sqlite3.IntegrityError:
            raise ValueError("There is already an account with this email.") from None
        return aid

    def check_password(self, email: str, password: str):
        a = self._one("select * from people where email=?", email.lower())
        a = a if a and a["password"] else None              # added with a phone, and never opened the invitation
        good = a["password"] if a else _hash("x")          # as slow for an unknown email
        same = secrets.compare_digest(_hash(password, bytes.fromhex(good.split(":")[0])), good)
        return a["id"] if a and same else None

    def log_in(self, person: str, days: int = 30) -> str:
        token = secrets.token_urlsafe(32)
        self._do("delete from logins where expires<?", time.time())
        self._do("insert into logins(token,account,expires,person) select ?,account,?,id from people where id=?", hashlib.sha256(token.encode()).hexdigest(),
                 time.time() + days * 86400, person)
        return token

    # ---- the people of a company who can log in: whoever opened it, and those they invited. An admin may do everything, a user has only a conversation of their own. ----

    def people(self, account: str) -> list:
        return self._all("select p.id, p.name, p.title, p.email, p.role, p.phone, p.password!='' as joined, p.id=p.account as first, p.id=coalesce((select b.id from people b where b.id=a.boss and b.account=a.id and b.role='admin'), a.id) as boss, "
                         "p.created from people p join accounts a on a.id=p.account where p.account=? order by first desc, p.created", account)

    def bossed(self, account: str, person: str) -> None:
        """Who has the last word here, for every employee of the company: not always whoever opened it."""
        p = self.person(person)
        if not p or p["account"] != account or p["role"] != "admin":
            raise ValueError("Not a valid request.")
        self._do("update accounts set boss=? where id=?", person, account)

    def move(self, person: str, email: str, password: str) -> None:
        """Another email to log in with. Everything else stays theirs: the chats, the password, what they connected."""
        p = self.person(person)
        if self.check_password(p["email"], password) != person:
            raise ValueError("The password is not right.")
        try:
            with self._lock, self._db:
                self._db.execute("update people set email=? where id=?", (email.lower(), person))
                self._db.execute("update accounts set email=? where id=?", (email.lower(), person))        # whoever opened the company stands there too
                self._db.execute("delete from links where person=?", (person,))
        except sqlite3.IntegrityError:
            raise ValueError("There is already an account with this email.") from None

    def rename(self, account: str, person: str, name: str, title: str) -> None:
        """What somebody is called and what they do here. What they wrote goes by the new name too."""
        p = self.person(person)
        if not p or p["account"] != account:
            raise ValueError("Not a valid request.")
        self._do("update people set name=?, title=? where id=?", name, title, person)
        if person != account and p["name"] != name:            # whoever opened the company stands in their messages without a name
            for table in ("messages", "waiting"):
                self._do(f"update {table} set writer=? where writer=? and employee in (select id from employees where account=?)", name, p["name"], account)

    def person(self, pid: str):
        return self._one("select id, account, name, title, email, role, phone from people where id=?", pid)

    def name(self, person: str) -> str:
        """"" for whoever opened the company: that is who its employees work for."""
        p = self._one("select name from people where id=? and id!=account", person)
        return p["name"] if p else ""

    def invites(self, account: str) -> list:
        return self._all("select id, name, email, role, expires from invites where account=? and expires>? and email not in (select email from people where account=?) order by created", account, time.time(), account)

    def invite(self, account: str, name: str, email: str, role: str = "admin", days: int = 7, phone: str = "") -> str:
        """-> the word that opens the invitation, once. Inviting the same address again ends the link before.
        phone: with one, they are somebody here from now on, on WhatsApp, also when they never open the link."""
        there = self._one("select id, account, password from people where email=?", email.lower())
        if there and (there["password"] or there["account"] != account):
            raise ValueError("There is already an account with this email.")
        if phone:
            self.free_phone(account, phone, there["id"] if there else "")
        if there:
            self._do("update people set name=?, role=?" + (", phone=?" if phone else "") + " where id=?", name, role, *([phone] if phone else []), there["id"])
        elif phone:
            self._do("insert into people(id,account,name,email,password,created,role,phone) values(?,?,?,?,'',?,?,?)", secrets.token_hex(8), account, name, email.lower(), time.time(), role, phone)
        word = secrets.token_urlsafe(32)
        with self._lock, self._db:
            self._db.execute("delete from invites where account=? and email=? or expires<?", (account, email.lower(), time.time()))
            self._db.execute("insert into invites(id,account,name,email,word,expires,created,role) values(?,?,?,?,?,?,?,?)", (secrets.token_hex(8), account, name, email.lower(), hashlib.sha256(word.encode()).hexdigest(),
                                                                         time.time() + days * 86400, time.time(), role))
        return word

    def invited(self, word: str):
        return self._one("select i.id, i.account, i.name, i.email, i.role, a.company from invites i join accounts a on a.id=i.account where i.word=? and i.expires>?",
                         hashlib.sha256(word.encode()).hexdigest(), time.time())

    def join(self, word: str, password: str) -> str:
        """-> the new person, or "" when the invitation has been used or has ended. The links that we make for customers (portal/house.py) are used here too."""
        if link := self.link(word):
            return self._use(link, password)
        secret = _hash(password)
        with self._lock, self._db:
            i = self.invited(word)
            if not i:
                return ""
            if there := self._one("select id from people where email=? and account=? and password=''", i["email"], i["account"]):
                self._db.execute("update people set password=? where id=?", (secret, there["id"]))
                self._db.execute("delete from invites where account=? and email=?", (i["account"], i["email"]))
                return there["id"]
            pid = secrets.token_hex(8)
            try:
                self._db.execute("insert into people(id,account,name,email,password,created,role) values(?,?,?,?,?,?,?)", (pid, i["account"], i["name"], i["email"], secret, time.time(), i["role"]))
            except sqlite3.IntegrityError:
                raise ValueError("There is already an account with this email.") from None
            self._db.execute("delete from invites where account=? and email=?", (i["account"], i["email"]))
        return pid

    # ---- for us, who run this business (portal/house.py) ----

    # We are nobody's company: our logins stand apart from those of the customers, and neither opens the other's pages.

    def owners(self) -> list:
        return self._all("select id, name, email, created from owners order by created")

    def owner(self, token: str):
        return self._one("select o.id, o.name, o.email from owner_logins l join owners o on o.id=l.owner where l.token=? and l.expires>?", hashlib.sha256((token or "").encode()).hexdigest(), time.time())

    def owner_password(self, email: str, password: str):
        o = self._one("select id, password from owners where email=?", email.lower())
        good = o["password"] if o else _hash("x")          # as slow for an unknown email
        same = secrets.compare_digest(_hash(password, bytes.fromhex(good.split(":")[0])), good)
        return o["id"] if o and same else None

    def owner_in(self, oid: str, days: int = 14) -> str:
        token = secrets.token_urlsafe(32)
        self._do("delete from owner_logins where expires<?", time.time())
        self._do("insert into owner_logins values(?,?,?)", hashlib.sha256(token.encode()).hexdigest(), oid, time.time() + days * 86400)
        return token

    def owner_out(self, token: str) -> None:
        self._do("delete from owner_logins where token=?", hashlib.sha256((token or "").encode()).hexdigest())

    def owner_link(self, name: str, email: str) -> str:
        """-> the word that lets one of us in, once: somebody new, or a new password for somebody who is here."""
        return self._new_link("owner", 7, name=name, email=email.lower())

    def owner_joins(self, word: str, password: str) -> str:
        i = self.link(word, ours=True)
        if not i or not self._do("delete from links where id=?", i["id"]).rowcount:
            return ""
        there, secret = self._one("select id from owners where email=?", i["email"]), _hash(password)
        if there:
            self._do("update owners set password=? where id=?", secret, there["id"])
            self._do("delete from owner_logins where owner=?", there["id"])
            return there["id"]
        oid = secrets.token_hex(8)
        self._do("insert into owners values(?,?,?,?,?)", oid, i["name"], i["email"], secret, time.time())
        return oid

    def owner_gone(self, oid: str) -> None:
        self._do("delete from links where kind='owner' and email=(select email from owners where id=?)", oid)
        self._do("delete from owner_logins where owner=?", oid)
        self._do("delete from owners where id=?", oid)

    def link(self, word: str, ours: bool = False):
        """ours: a link for one of us. It is no use on the customers' page, and theirs is no use on ours."""
        return self._one("select * from links where word=? and expires>? and (kind='owner')=?", hashlib.sha256((word or "").encode()).hexdigest(), time.time(), int(ours))

    def _new_link(self, kind: str, days: int, **of) -> str:
        word = secrets.token_urlsafe(32)
        self._do("delete from links where kind=? and email=? or expires<?", kind, of["email"], time.time())        # the one before ends
        self._do("insert into links(id,word,kind,person,company,name,email,expires,created) values(?,?,?,?,?,?,?,?,?)", secrets.token_hex(8), hashlib.sha256(word.encode()).hexdigest(), kind,
                 of.get("person", ""), of.get("company", ""), of.get("name", ""), of["email"], time.time() + days * 86400, time.time())
        return word

    def opening(self, company: str, name: str, email: str) -> str:
        """-> the word that lets a new customer open their company, once, without the invite code."""
        if self._one("select id from people where email=?", email.lower()):
            raise ValueError("There is already an account with this email.")
        return self._new_link("open", 14, company=company, name=name, email=email.lower())

    def openings(self, kind: str = "open") -> list:
        return self._all("select id, company, name, email, expires from links where kind=? and expires>? order by created desc", kind, time.time())

    def close_opening(self, id: str) -> None:
        self._do("delete from links where kind in ('open','owner') and id=?", id)

    def for_test(self, account: str, on: bool) -> None:
        self._do("update accounts set test=? where id=?", "1" if on else "0", account)

    def new_password(self, pid: str) -> str:
        """-> the word that lets somebody choose a new password, once."""
        p = self._one("select email, name, password, (select company from accounts where id=account) as company from people where id=?", pid)
        if not p or not p["password"]:
            raise ValueError("They didn’t open their invitation yet. Their admin can send a new link.")
        return self._new_link("password", 2, person=pid, company=p["company"], name=p["name"], email=p["email"])

    def _use(self, link: dict, password: str) -> str:
        if not self._do("delete from links where id=?", link["id"]).rowcount:      # somebody else was a moment faster
            return ""
        if link["kind"] == "password":
            self._do("update people set password=? where id=?", _hash(password), link["person"])
            self._do("delete from logins where person=?", link["person"])
            return link["person"] if self.person(link["person"]) else ""
        return self.sign_up(link["company"], link["email"], password, link["name"])

    def companies(self) -> list:
        return self._all("select id, company, email, paused, test, price, created from accounts order by created")

    def priced(self, account: str, dollars: str) -> None:
        """What this company pays us a month. "" = not set."""
        self._do("update accounts set price=? where id=?", dollars, account)

    def remove_company(self, account: str) -> None:
        """All that is left of a company once its employees are gone (Office.close_company): its people, their logins, what it told and what it connected.
        What stays: what we did there (house_log), what it cost (spent), and that a number of ours was theirs, so that no other company gets it."""
        with self._lock, self._db:
            for table, column in (("logins", "person"), ("signatures", "owner"), ("seen", "person"), ("shown", "person"), ("phones", "person"), ("links", "person")):
                self._db.execute(f"delete from {table} where {column} in (select id from people where account=?)", (account,))
            self._db.execute("delete from links where kind='open' and email in (select email from people where account=?)", (account,))
            for table in ("opens", "going"):
                self._db.execute({"opens": "delete from opens where folder in (select id from folders where account=?)", "going": "delete from going where line in (select id from lines where account=?)"}[table], (account,))
            self._db.execute("update came set done=1, message='', chat='' where line in (select id from lines where account=?)", (account,))
            self._db.execute("delete from connections where substr(employee,1,length(?))=?", (account, account))
            self._db.execute("delete from usage where employee=?", (account,))
            self._db.execute("delete from lines where account=? and own!=''", (account,))
            for table in ("logins", "invites", "folders", "signed", "people"):
                self._db.execute(f"delete from {table} where account=?", (account,))
            self._db.execute("delete from accounts where id=?", (account,))

    def paused(self, account: str) -> bool:
        return bool((self._one("select paused from accounts where id=?", account) or {"paused": ""})["paused"])

    def pause(self, account: str, on: bool) -> None:
        """Nobody at this company works while it is on hold: everything looks for status working."""
        with self._lock, self._db:
            self._db.execute("update accounts set paused=? where id=?", ("1" if on else "", account))
            self._db.execute("update employees set status=? where account=? and status=?", (*(("paused", account, "working") if on else ("working", account, "paused")),))

    def activity(self, since: float) -> dict:
        """{employee: how many messages people wrote to it since then, and when the last one was}"""
        return {r["employee"]: r for r in self._all("select employee, sum(created>=?) as week, max(created) as last from messages where who='person' group by employee", since)}

    def failed(self, eid: str, since: float) -> int:
        return self._one("select count(*) as n from messages where employee=? and status='failed' and created>=?", eid, since)["n"]

    def last_seen(self, account: str) -> dict:
        """{person: when they last logged in or wrote}. A login is good for 30 days."""
        out = {r["person"]: r["at"] for r in self._all("select person, max(expires)-30*86400 as at from logins where account=? group by person", account)}
        for r in self._all("select m.room, max(m.created) as at from messages m join people p on p.id=m.room where p.account=? and m.who='person' group by m.room", account):
            out[r["room"]] = max(r["at"], out.get(r["room"], 0))
        return out

    def all_lines(self) -> list:
        return self._all("select id, number, ref, sealed, employee, account, created from lines order by created")

    def drop_line(self, id: str) -> None:
        """A number that never started to work: a mistake in it, or its link has ended."""
        if not self._do("delete from lines where id=? and sealed='' and employee=''", id).rowcount:
            raise ValueError("Only a number that is still waiting can be removed.")

    def wrote_down(self, account: str, who: str, act: str, whom: str = "") -> None:
        self._do("insert into house_log(account,at,who,act,whom) values(?,?,?,?,?)", account, time.time(), who, act, whom)

    def did(self, account: str) -> list:
        return self._all("select at, who, act, whom from house_log where account=? order by id desc limit 20", account)

    def free_phone(self, account: str, phone: str, pid: str = "") -> None:
        if self._one("select id from people where account=? and phone=? and id!=?", account, phone, pid):
            raise ValueError("Someone here already has this phone.")

    def by_phone(self, account: str, phone: str):
        """Who this is, as it stands on the Users page."""
        return self._one("select id, account, name, role from people where account=? and phone=? and phone!=''", account, phone)

    def expect(self, account: str, iid: str, phone: str) -> bool:
        """The phone of somebody who was invited and did not open the link yet: from now on they are somebody here, and the link still works. -> is there such an invitation"""
        i = self._one("select * from invites where account=? and id=?", account, iid)
        if i and phone:
            self.free_phone(account, phone)
            self._do("insert into people(id,account,name,email,password,created,role,phone) values(?,?,?,?,'',?,?,?)", secrets.token_hex(8), account, i["name"], i["email"], time.time(), i["role"], phone)
        return bool(i)

    def their_phone(self, account: str, pid: str, phone: str) -> None:
        """The phone somebody writes from; "" for none. Any other phone of theirs is no longer them."""
        if phone:
            self.free_phone(account, phone, pid)
        self._do("update people set phone=? where account=? and id=?", phone, account, pid)
        for p in self._all("select employee from phones where person=? and phone!=?", pid, phone):
            self.drop_phone(p["employee"], pid)

    def spoke(self, pid: str) -> bool:
        """Has this person written to an employee in private?"""
        return bool(self._one("select 1 as x from messages where room=? and who='person'", pid))

    def role(self, account: str, pid: str, role: str) -> None:
        if not self._do("update people set role=? where account=? and id=? and id!=account", role, account, pid).rowcount:
            return                                                             # nobody of this company
        for s in self._all("select employee from shown where person=? and since<0", pid) if role != "admin" else []:       # a user's chat can't be private: only from now on
            self.private(s["employee"], pid, False)

    def private(self, eid: str, pid: str, on: bool) -> None:
        """Somebody's own chat with an employee: only for them, or for the other admins too. What was said while it was private stays theirs."""
        self._do("insert or replace into shown values(?,?,case when ? then -1 else (select coalesce(max(id),0) from messages where employee=?) end)", pid, eid, on, eid)

    def shown_from(self, eid: str) -> dict:
        """{person: the message after which other admins can read their chat, -1 = it is private}. Not here: all of it."""
        return {s["person"]: s["since"] for s in self._all("select person, since from shown where employee=?", eid)}

    def part(self, account: str, pid: str) -> None:
        """Someone no longer has access, from this moment; or an invitation ends. Whoever opened the company stays."""
        with self._lock, self._db:
            self._db.execute("delete from invites where account=? and email=(select email from people where account=? and id=? and id!=account)", (account, account, pid))
            if self._db.execute("delete from people where account=? and id=? and id!=account", (account, pid)).rowcount:
                self._db.execute("delete from logins where person=?", (pid,))
                self._db.execute("delete from signatures where owner=?", (pid,))
                self._db.execute("delete from going where exists(select 1 from phones p where p.person=? and p.line=going.line and p.chat=going.chat)", (pid,))
                self._db.execute("delete from phones where person=?", (pid,))
                self._db.execute("delete from seen where person=?", (pid,))
                self._db.execute("delete from shown where person=?", (pid,))
                self._db.execute("delete from planned where room=?", (pid,))
                self._db.execute("delete from waiting where person=? or room=?", (pid, pid))
                self._db.execute("update circles set person='' where person=?", (pid,))
            self._db.execute("delete from invites where account=? and id=?", (account, pid))

    def account(self, token: str):
        return self._one("select a.id, a.company, a.about, p.email, p.id as person, p.role from logins l join accounts a on a.id=l.account join people p on p.id=l.person "
                         "where l.token=? and l.expires>?",
                         hashlib.sha256((token or "").encode()).hexdigest(), time.time())

    def about(self, account: str) -> dict:
        """What the company told about itself, once, for every employee it hires."""
        return self._one("select about from accounts where id=?", account)["about"]

    def tell(self, account: str, about: dict) -> None:
        self._do("update accounts set about=? where id=?", json.dumps(about, ensure_ascii=False), account)

    def shared(self, account: str) -> list:
        """What every employee of this company knows."""
        return self._one("select shared from accounts where id=?", account)["shared"]

    def share(self, account: str, lines: list) -> None:
        self._do("update accounts set shared=? where id=?", json.dumps(lines, ensure_ascii=False), account)

    def site(self, account: str) -> dict:
        """What was read on the company's website (portal/site.py), and how the reading goes."""
        return self._one("select website from accounts where id=?", account)["website"]

    def put_site(self, account: str, site: dict) -> None:
        self._do("update accounts set website=? where id=?", json.dumps(site, ensure_ascii=False), account)

    def company(self, account: str) -> str:
        return self._one("select company from accounts where id=?", account)["company"]

    def put_on(self, email: str, model: str) -> str:
        """The model this company's employees run on; "" = the usual one. -> the company's id."""
        a = self._one("select id from accounts where email=?", email.lower())
        if not a:
            raise ValueError("There is no company with this email.")
        self._do("update accounts set model=? where id=?", model, a["id"])
        return a["id"]

    def model_of(self, eid: str) -> str:
        r = self._one("select a.model from employees e join accounts a on a.id=e.account where e.id=?", eid) or self._one("select model from accounts where id=?", eid)
        return r["model"] if r else ""

    def log_out(self, token: str) -> None:
        self._do("delete from logins where token=?", hashlib.sha256((token or "").encode()).hexdigest())

    # ---- logins for websites (portal/logins.py) ----

    def keep_site(self, eid: str, site: str, sealed: str) -> None:
        self._do("insert or replace into sites(employee, site, sealed, at) values(?,?,?,?)", eid, site, sealed, time.time())

    def drop_site(self, eid: str, site: str) -> None:
        self._do("delete from sites where employee=? and site=?", eid, site)

    def sites(self, eid: str) -> list:
        return self._all("select site, sealed, cookies, used from sites where employee=? order by site", eid)

    def site_used(self, eid: str, site: str) -> None:
        self._do("update sites set used=? where employee=? and site=?", time.time(), eid, site)

    def site_cookies(self, eid: str, site: str, sealed: str) -> None:
        self._do("update sites set cookies=? where employee=? and site=?", sealed, eid, site)

    # ---- signatures (portal/signing.py) ----

    def keep_signature(self, owner: str, sealed: str) -> None:
        self._do("insert or replace into signatures values(?,?,?)", owner, sealed, time.time())

    def drop_signature(self, owner: str) -> None:
        self._do("delete from signatures where owner=?", owner)

    def signature(self, owner: str) -> str:
        return (self._one("select sealed from signatures where owner=?", owner) or {"sealed": ""})["sealed"]

    def signed_since(self, owner: str) -> float:
        """When it was put here; 0 when it is not."""
        return (self._one("select at from signatures where owner=?", owner) or {"at": 0})["at"]

    def sign(self, account: str, eid: str, person: str, file: str, at: float, was: str, became: str) -> None:
        """Stays also when the employee goes: it says who agreed to what."""
        self._do("insert into signed(account,employee,person,file,at,was,became) values(?,?,?,?,?,?,?)", account, eid, person, file, at, was, became)

    def signed(self, eid: str, person: str) -> list:
        return self._all("select file, at from signed where employee=? and person=? order by id desc limit 10", eid, person)

    # ---- employees ----

    def hire(self, account: str, answers: dict) -> str:
        eid = secrets.token_hex(8)
        self._do("insert into employees(id,account,status,answers,created) values(?,?,?,?,?)",
                 eid, account, "writing", json.dumps(answers, ensure_ascii=False), time.time())
        return eid

    # An employee always comes with what its whole company knows.
    WHO = ("select e.*, a.shared, a.website, a.company, a.email as company_email, c.email as google_email, c.can, c.status as google, "
           "t.email as their_email, t.status as their_calendar, t.can as their_can, b.status as books, t.person as their_person, c.tells as tells, t.tells as their_tells "
           "from employees e join accounts a on a.id=e.account left join connections c on c.employee=e.id "
           "left join connections t on t.employee=e.id||'+person' left join connections b on b.employee=e.account||'+books' ")

    def employees(self, account: str = None) -> list:
        if account is None:
            return [self._made(e) for e in self._all(self.WHO + "order by e.created")]
        return [self._made(e) for e in self._all(self.WHO + "where e.account=? order by e.created", account)]

    def _made(self, e: dict) -> dict:
        people = [{**p, "name": p["name"] or (called((e["answers"] or {}).get("you")) if p["first"] else "")} for p in self.people(e["account"]) if p["joined"]]
        team = [json.loads(c["profile"]) if isinstance(c["profile"], str) else c["profile"] for c in self._all("select profile from employees where account=? and id!=? and status='working' order by created", e["account"], e["id"])]
        name = lambda own: next((p["name"] or p["email"] for p in people if p["id"] == self.hears(e, own)), "")
        return {**e, "people": people, "told": name(True), "their_told": name(False), "team": [{"name": c.get("name", ""), "job": c.get("job_title", "")} for c in team if c], "their_name": next((p["name"] for p in people if p["id"] == e["their_person"]), ""), "made": [{"name": f["name"], "link": f["link"]} for f in self.files(e["id"]) if f["name"]],
                "folders": self.folders(e["account"], e["id"]), "internet": self.may(e["id"], "internet") != "off",
                "whatsapp": bool(self.phones(e["id"]))}

    def hears(self, e: dict, own: bool) -> str:
        """Who is told of new email: in her own mailbox, or in the office's. Whoever the managers chose; else whoever opened the company, or connected the mailbox.
        "" = nobody: the one who connected it does not work here any more."""
        people = {p["id"]: p["role"] == "admin" for p in self.people(e["account"])}
        chosen, by = (e["tells"], e["account"]) if own else (e["their_tells"], e["their_person"])
        return chosen if people.get(chosen) else by if people.get(by) else e["account"] if by in people else ""

    def employee(self, eid: str, account: str = None):
        """account: whose employee it must be. None only for the portal's own work (nights, replies)."""
        e = self._one(self.WHO + "where e.id=?", eid)
        return self._made(e) if e and (account is None or e["account"] == account) else None

    def update(self, eid: str, **values) -> None:
        cols = [k for k in values if k in {"status", "answers", "profile", "knowledge", "session",
                                           "nights_on", "slept_to", "error", "skills", "strangers"}]
        if len(cols) != len(values):
            raise KeyError(sorted(set(values) - set(cols)))
        self._do(f"update employees set {', '.join(c + '=?' for c in cols)} where id=?",
                 *[json.dumps(values[c], ensure_ascii=False) if c in JSON_COLUMNS else values[c] for c in cols], eid)

    def remove(self, eid: str) -> None:
        with self._lock, self._db:
            for table in ("messages", "nights", "usage", "connections", "asks", "made", "inbox", "looked_back", "allowed", "planned", "opens", "news", "waiting", "phones", "going", "circles", "kept", "seen", "judged", "shown", "counted"):
                self._db.execute(f"delete from {table} where employee=?", (eid,))
            for table in ("connections", "inbox"):
                self._db.execute(f"delete from {table} where employee=?", (eid + "+person",))
            self._db.execute("delete from sites where employee=?", (eid,))
            self._db.execute("delete from opens where folder in (select id from folders where owner=?)", (eid,))
            self._db.execute("delete from folders where owner=?", (eid,))
            self._db.execute("delete from lines where employee=? and own!=''", (eid,))          # a number that the company brought is never anybody else's
            self._db.execute("update lines set employee='' where employee=?", (eid,))           # one of ours stays with this company: people still write to it
            self._db.execute("delete from employees where id=?", (eid,))

    # ---- shared folders (portal/folders.py) ----

    def folders(self, account: str, eid: str = "") -> list:
        """The company's, or those this employee can open: [{id, name, owner, was, can, with: [{id, can}]}]. was: its name before."""
        out = []
        for f in self._all("select * from folders where account=? order by created, id", account):
            with_ = [{"id": w["employee"], "can": w["how"]} for w in self._all("select employee, how from opens where folder=? order by employee", f["id"])]
            can = "change" if f["owner"] == eid else next((w["can"] for w in with_ if w["id"] == eid), "")
            if can or not eid:
                out.append({**f, "can": can, "with": with_})
        return out

    def folder(self, fid: str, account: str):
        return self._one("select * from folders where id=? and account=?", fid, account)

    def new_folder(self, account: str, owner: str, name: str, was: str) -> str:
        fid = secrets.token_hex(8)
        self._do("insert into folders values(?,?,?,?,?,?)", fid, account, owner, name, was, time.time())
        return fid

    def drop_folder(self, fid: str) -> None:
        self._do("delete from opens where folder=?", fid)
        self._do("delete from folders where id=?", fid)

    def open_folder(self, fid: str, eid: str, can: str) -> None:
        self._do("delete from opens where folder=? and employee=?", fid, eid)
        if can:
            self._do("insert into opens values(?,?,?)", fid, eid, can)

    def news(self, eid: str, text: str, room: str = "") -> None:
        """Something the employee has to know, with the next message it gets. room: only in that conversation."""
        self._do("insert into news(employee,text,room) values(?,?,?)", eid, text, room)

    def no_news(self, eid: str, text: str, room: str) -> None:
        self._do("delete from news where employee=? and text=? and room=?", eid, text, room)

    def told(self, eid: str, room: str = "") -> list:
        got = self._all("select id, text from news where employee=? and room in ('',?) order by id", eid, room)
        if got:
            self._do("delete from news where employee=? and room in ('',?) and id<=?", eid, room, got[-1]["id"])
        return [n["text"] for n in got][-10:]

    # ---- WhatsApp (portal/whatsapp.py) ----

    def add_line(self, id: str, number: str, url: str, word: str) -> None:
        """A number, not yet working: its secrets are still to come."""
        self._do("insert into lines(id,number,url,word,created) values(?,?,?,?,?)", id, number, url, word, time.time())

    def service(self) -> str:
        """The address of the WhatsApp service: one for everybody, and we put it in with the numbers of our own. "" before there is any."""
        return (self._one("select url from lines where own='' order by created desc limit 1") or {"url": ""})["url"]

    def own_line(self, id: str, eid: str, number: str, ref: str, url: str, sealed: str) -> bool:
        """A number that the company brought for this employee; ref is what the service calls it. -> False when the employee has one, or this one already works here."""
        with self._lock, self._db:
            return self._db.execute("insert into lines(id,number,ref,url,sealed,employee,own,created,account) select ?,?,?,?,?,?,'1',?,(select account from employees where id=?) where not exists(select 1 from lines where employee=? or sealed!='' and (ref=? or number!='' and number=?))",
                                    (id, number, ref, url, sealed, eid, time.time(), eid, eid, ref, number)).rowcount > 0

    def drop_own_line(self, eid: str) -> None:
        with self._lock, self._db:
            for r in self._db.execute("select id from lines where employee=? and own!=''", (eid,)).fetchall():
                for table in ("phones", "came", "going", "hushed"):      # the next number at this address counts its messages from the beginning
                    self._db.execute(f"delete from {table} where line=?", (r["id"],))
                self._db.execute("delete from lines where id=?", (r["id"],))

    def line(self, id: str):
        return self._one("select * from lines where id=?", id)

    def lines(self) -> list:
        """Every number that works."""
        return self._all("select * from lines where sealed!='' order by created")

    def line_for(self, word: str, since: float):
        return self._one("select * from lines where word=? and word!='' and created>?", word, since)

    def line_ready(self, id: str, sealed: str) -> None:
        self._do("update lines set sealed=?, word='' where id=?", sealed, id)

    def line_of(self, eid: str):
        """The number of an employee, or None."""
        return self._one("select * from lines where employee=? and sealed!=''", eid)

    def account_name(self, account: str) -> str:
        return (self._one("select company from accounts where id=?", account) or {"company": ""})["company"]

    def free_line(self, account: str):
        """One that this company had before, or a new one. Never one that worked for another company: its people still write to it."""
        return self._one("select * from lines where employee='' and sealed!='' and account in ('',?) order by account='', created limit 1", account)

    def hush(self, line: str, chat: str, until: float) -> None:
        self._do("insert or replace into hushed values(?,?,?)", line, chat, until)

    def hushed(self, line: str, chat: str) -> bool:
        """Did this phone just show that it looks for another company? Then what it writes here is nobody's to read."""
        return bool(self._one("select 1 as x from hushed where line=? and chat=? and until>?", line, chat, time.time()))

    def take_line(self, id: str, eid: str) -> bool:
        """From now on this is the employee's own number, unless it is somebody else's, or they have another."""
        with self._lock, self._db:
            return self._db.execute("update lines set employee=?, account=(select account from employees where id=?) where id=? and employee in ('',?) and account in ('',(select account from employees where id=?))"
                                    " and not exists(select 1 from lines where employee=? and id!=?)", (eid, eid, id, eid, eid, eid, id)).rowcount > 0

    def phone(self, eid: str, person: str = ""):
        """person: "" is whoever opened the company."""
        return self._one("select * from phones where employee=? and person=" + self.WHOSE, eid, person, eid)

    def phones(self, eid: str) -> list:
        return self._all("select * from phones where employee=? order by created", eid)

    def phone_of(self, line: str, chat: str):
        return self._one("select * from phones where line=? and chat=?", line, chat)

    def add_phone(self, eid: str, person: str, line: str, chat: str, phone: str) -> None:
        """One phone for each person: the last one connected. And a phone is one person's."""
        with self._lock, self._db:
            self._db.execute("delete from phones where employee=? and person=? or line=? and chat=?", (eid, person, line, chat))
            self._db.execute("insert into phones(employee,person,line,chat,phone,created) values(?,?,?,?,?,?)", (eid, person, line, chat, phone, time.time()))

    def drop_phone(self, eid: str, person: str) -> None:
        with self._lock, self._db:
            for p in self._db.execute("select line, chat from phones where employee=? and person=?", (eid, person)).fetchall():
                self._db.execute("delete from going where line=? and chat=?", tuple(p))
            self._db.execute("delete from phones where employee=? and person=?", (eid, person))
            for table in ("going", "circles"):                         # and the groups, when it was the last one
                self._db.execute(f"delete from {table} where employee=? and not exists(select 1 from phones where employee=?)" + " and kind='group'" * (table == "circles"), (eid, eid))

    def circle(self, line: str, chat: str, eid: str, person: str) -> None:
        """A group where someone this employee works for writes too. person: the last of them who did."""
        self._do("insert into circles(line,chat,employee,created,person) values(?,?,?,?,?) on conflict(line,chat) do update set employee=excluded.employee,person=excluded.person",
                 line, chat, eid, time.time(), person)

    def guest(self, line: str, chat: str, eid: str, person: str, name: str, phone: str) -> None:
        """Somebody from outside who writes to the employee. person: who is asked when they need something."""
        self._do("insert into circles(line,chat,employee,created,person,name,kind,phone) values(?,?,?,?,?,?,'guest',?) on conflict(line,chat) do update set employee=excluded.employee,"
                 "person=excluded.person,name=excluded.name,phone=excluded.phone", line, chat, eid, time.time(), person, name, phone)

    def guests(self, eid: str) -> list:
        """Everybody from outside who wrote, the last one first: [{id, name, phone, line}]"""
        return self._all("select 'guest:'||c.chat as id, c.name, c.phone, c.line from circles c join (select room, max(id) as last from messages where employee=? and room like 'guest:%' group by room) m "
                         "on m.room='guest:'||c.chat where c.employee=? and c.kind='guest' order by m.last desc limit 200", eid, eid)

    def judged(self, eid: str) -> dict:
        """Which lines may be told to people from outside, as far as somebody looked: {line: yes or no}"""
        return {r["line"]: bool(r["ok"]) for r in self._all("select line, ok from judged where employee=?", eid)}

    def judge(self, eid: str, lines: dict) -> None:
        for line, ok in lines.items():
            self._do("insert or replace into judged values(?,?,?)", eid, line, int(ok))

    def room_at(self, eid: str, chat: str) -> str:
        """The room of a WhatsApp chat that is nobody's own."""
        return f"{(self._one('select kind from circles where employee=? and chat=?', eid, chat) or {'kind': 'group'})['kind']}:{chat}"

    def line_owner(self, line: str) -> str:
        return (self._one("select employee from lines where id=?", line) or {"employee": ""})["employee"]

    def guest_answers(self, eid: str, room: str = "") -> int:
        """How often people from outside got an answer in the last 24 hours: in this conversation, or all of them."""
        return self._one("select count(*) as n from messages where employee=? and who='employee' and created>? and " + ("room=?" if room else "room like 'guest:%'"),
                         eid, time.time() - 86400, *([room] if room else []))["n"]

    def called(self, line: str, chat: str, name: str) -> None:
        """What the group is called on WhatsApp. It can change there at any time."""
        self._do("update circles set name=? where line=? and chat=? and name!=?", name, line, chat, name)

    def host(self, eid: str, chat: str) -> str:
        """Who a question about this group goes to."""
        return (self._one("select person from circles where employee=? and chat=?", eid, chat) or {"person": ""})["person"]

    def groups(self, eid: str) -> list:
        """[{id, name: "" until the gateway tells, with: the names of who wrote there}]"""
        names = {f"group:{c['chat']}": c["name"] for c in self._all("select chat,name from circles where employee=?", eid)}
        return [{"id": r["room"], "name": names.get(r["room"], ""), "with": [w["writer"] for w in self._all("select writer, max(id) as last from messages where employee=? and room=? and writer!='' group by writer "
                                                                              "order by last desc limit 4", eid, r["room"])]}
                for r in self._all("select room, max(id) as last from messages where employee=? and room like 'group:%' group by room order by last desc limit 20", eid)]

    def circles(self, eid: str) -> list:
        return self._all("select line,chat,name from circles where employee=? and kind='group' order by created", eid)

    def in_circle(self, line: str, chat: str, eid: str) -> bool:
        return bool(self._one("select 1 as x from circles where line=? and chat=? and employee=?", line, chat, eid))

    def kept(self, line: str, seq: int, eid: str, name: str = "") -> str:
        """The file of a message in a group, once it is in the employee's folder. -> its name there, or \"\" """
        if name:
            self._do("insert or replace into kept values(?,?,?,?)", line, seq, eid, name)
        return (self._one("select name from kept where line=? and seq=? and employee=?", line, seq, eid) or {"name": ""})["name"]

    def phones_on(self, line: str) -> list:
        """The phones that are connected to this number."""
        return self._all("select * from phones where line=? order by created", line)

    def asking(self, p: dict, n: int) -> None:
        """The question that is the last thing this phone got; 0 = something else was."""
        self._do("update phones set asking=?, asked=? where employee=? and person=?", n, time.time(), p["employee"], p["person"])

    def owe(self, p: dict, mid: int) -> None:
        self._do("update phones set owes=? where employee=? and person=?", mid, p["employee"], p["person"])

    def owed(self) -> list:
        return self._all("select * from phones where owes>0")

    def trouble(self, eid: str, what: str, chat: str = "") -> None:
        """chat: only of this phone."""
        self._do("update phones set trouble=? where employee=? and (chat=? or ?='')", what, eid, chat, chat)

    def came(self, line: str, seq: int, chat: str, message: dict) -> bool:
        """The same one twice is one. -> is it new?"""
        return self._do("insert or ignore into came(line,seq,chat,message,at) values(?,?,?,?,?)", line, seq, chat, json.dumps(message, ensure_ascii=False), time.time()).rowcount > 0

    def new_came(self) -> list:
        return [{**c, "message": json.loads(c["message"])} for c in self._all("select * from came where done=0 order by line, seq")]

    def came_done(self, line: str, seq: int) -> None:
        """Its number stays, so that it is known when it comes again; what it said goes."""
        self._do("update came set done=1, message='', chat='' where line=? and seq=?", line, seq)

    def last_came(self, line: str) -> int:
        return self._one("select coalesce(max(seq),0) as n from came where line=?", line)["n"]

    def go(self, line: str, chat: str, eid: str, text: str, file: str = "", ask: int = 0, due: float = 0, react: str = "", message: int = 0) -> None:
        """react: text is an emoji for the message with this id on WhatsApp. message: which of ours this is."""
        self._do("insert into going(line,chat,employee,text,file,ask,key,due,created,react,message) values(?,?,?,?,?,?,?,?,?,?,?)", line, chat, eid, text, file, ask,
                 secrets.token_hex(12), due, time.time(), react, str(message))

    def new_going(self) -> list:
        return self._all("select * from going order by id")

    def gone(self, n: int) -> None:
        self._do("delete from going where id=?", n)

    # ---- what is locked with our key (portal/google.py) ----

    def locked(self) -> list:
        """[(table, column, id, whose it is, sealed)]"""
        out = []
        for table, column, sealed in (("connections", "employee", "secret"), ("lines", "id", "sealed"), ("ours", "name", "value"), ("signatures", "owner", "sealed")):
            with self._lock:
                out += [(table, column, r[0], r[0], r[1]) for r in self._db.execute(f"select {column}, {sealed} from {table} where {sealed}!=''" + " and name='google'" * (table == "ours")).fetchall()]
        return out

    def lock_again(self, table: str, column: str, id: str, sealed: str, was: str) -> None:
        name = {"connections": "secret", "lines": "sealed", "ours": "value", "signatures": "sealed"}[table]
        self._do(f"update {table} set {name}=? where {column}=? and {name}=?", sealed, id, was)

    # ---- Google ----

    def google_app(self) -> str:
        return (self._one("select value from ours where name='google'") or {"value": ""})["value"]

    def set_google_app(self, sealed: str) -> None:
        self._do("insert or replace into ours values('google',?)", sealed)

    def connect(self, eid: str, email: str, can: list, sealed: str, person: str = "") -> None:
        old = self.connection(eid) or {}
        if old.get("email") != email:
            self._do("delete from inbox where employee=?", eid)         # another mailbox than before
        self._do("insert or replace into connections(employee,email,can,secret,created,person,tells) values(?,?,?,?,?,?,?)",
                 eid, email, json.dumps(can), sealed, time.time(), person, old.get("tells", "") if old.get("email") == email else "")

    def told_to(self, eid: str, person: str) -> None:
        """Who hears of new email in this mailbox."""
        self._do("update connections set tells=? where employee=?", person, eid)

    def whose(self, eid: str, person: str) -> None:
        """person: whoever this mailbox and calendar belong to. Only to call them by name: what may be read goes by what is locked inside."""
        self._do("update connections set person=? where employee=?", person, eid)

    def of_people(self) -> list:
        """The mailboxes and calendars of people that don't say yet whose they are."""
        return [c["employee"] for c in self._all("select employee from connections where employee like '%+person' and person=''")]

    def connection(self, eid: str):
        return self._one("select * from connections where employee=?", eid)

    def uses(self, email: str) -> bool:
        return bool(self._one("select 1 as x from connections where email=?", email))

    def connection_status(self, eid: str, status: str) -> None:
        self._do("update connections set status=? where employee=?", status, eid)

    def disconnect(self, eid: str) -> None:
        self._do("delete from connections where employee=?", eid)
        self._do("delete from inbox where employee=?", eid)

    def make(self, eid: str, file: str, name: str = "", link: str = "") -> None:
        """A file in Google Drive that this employee made."""
        self._do("insert or replace into made(employee,file,name,link) values(?,?,?,?)", eid, file, name, link)

    def files(self, eid: str) -> list:
        """The files it made, the newest first."""
        return self._all("select file, name, link from made where employee=? order by rowid desc limit 30", eid)

    def looked_back(self, eid: str) -> tuple:
        """-> (the last message whose news is written down, when that was)"""
        r = self._one("select * from looked_back where employee=?", eid)
        return (r["upto"], r["at"]) if r else (0, 0)

    def look_back(self, eid: str, upto: int, at: float) -> None:
        self._do("insert or replace into looked_back values(?,?,?)", eid, upto, at)

    def made(self, eid: str, file: str) -> bool:
        return bool(self._one("select 1 as x from made where employee=? and file=?", eid, file))

    def allow(self, eid: str, power: str, how: str) -> None:
        """how: always (without asking), ask, or off (the internet)."""
        self._do("insert or replace into allowed values(?,?,?,?)", eid, power, how, time.time())

    def may(self, eid: str, power: str) -> str:
        """-> always, ask, or "" when the person has not decided yet"""
        return (self._one("select how from allowed where employee=? and power=?", eid, power) or {"how": ""})["how"]

    # ---- plans ----

    def plan(self, eid: str, text: str, job: bool, at: str, repeat: str, days: list, email: bool, due: float, room: str = "", goes: list = ()) -> int:
        """at: the first time, as the clock on the wall says it; due: the next time. room: where it was asked for; goes: the conversations it reaches instead."""
        return self._do("insert into planned(employee,text,job,at,repeat,days,email,due,created,goes,room) values(?,?,?,?,?,?,?,?,?,?," + self.WHOSE + ")", eid, text, int(job),
                        at, repeat, json.dumps(days), int(email), due, time.time(), json.dumps(list(goes)), room, eid).lastrowid

    def plan_goes(self, eid: str, n: int, goes: list) -> None:
        self._do("update planned set goes=? where employee=? and id=?", json.dumps(goes), eid, n)

    def plans(self, eid: str) -> list:
        return self._all("select * from planned where employee=? and due>0 order by due", eid)

    def unplan(self, eid: str, n: int) -> bool:
        return bool(self._do("delete from planned where employee=? and id=? and due>0", eid, n).rowcount)

    def due(self, job: bool, now: float) -> list:
        return self._all("select * from planned where job=? and due>0 and due<=? order by due", int(job), now)

    def planned_next(self, n: int, due: float) -> None:
        """due: 0 when there is no next time. A job is under way from here until `planned_done`."""
        self._do("update planned set due=?, running=job where id=?", due, n)

    def planned_done(self, n: int) -> None:
        self._do("update planned set running=0 where id=?", n)
        self._do("delete from planned where id=? and due=0", n)

    def cut_off(self) -> list:
        """Jobs that were under way when the portal stopped."""
        return self._all("select * from planned where running=1")

    # What an employee wanted to do outside, and what the person answered. Kept: it is the record of who said yes.
    ASKED = "select id, message, what, status, answered from asks where employee=? "

    def ask(self, eid: str, mid: int, what: dict, call: tuple = None) -> int:
        """call: (tool, arguments) of something that waits for a yes without anybody waiting for it."""
        return self._do("insert into asks(employee,message,what,created,call) values(?,?,?,?,?)", eid, mid,
                        json.dumps(what, ensure_ascii=False), time.time(), json.dumps(call, ensure_ascii=False) if call else "").lastrowid

    def take(self, eid: str, n: int, status: str):
        """The first press counts. -> (tool, arguments) that waited for it, or None"""
        with self._lock:
            row = self._one("select call from asks where employee=? and id=? and status='open' and call!=''", eid, n)
            if row:
                self.answer(n, status)
        return tuple(json.loads(row["call"])) if row else None

    def went(self, n: int, status: str) -> None:
        self._do("update asks set status=? where id=?", status, n)

    def pressed(self, eid: str, since: float, room: str = "") -> list:
        """What was decided on the page while nobody was talking, about what was asked in this conversation."""
        return self._all(self.ASKED + "and call!='' and status!='open' and answered>? and message in (select id from messages where employee=? and room=" + self.WHOSE + ") order by id",
                         eid, since, eid, room, eid)

    def inbox(self, eid: str) -> dict:
        return self._one("select * from inbox where employee=?", eid) or {"place": "", "seen": 0, "day": "", "turns": 0}

    def read_to(self, eid: str, place: str, seen: float, day: str, turns: int) -> None:
        self._do("insert or replace into inbox values(?,?,?,?,?)", eid, place, seen, day, turns)

    def asked(self, eid: str, n: int):
        return self._one(self.ASKED + "and id=?", eid, n)

    def sent_in(self, room: str, path: str) -> bool:
        """Is this a file that an employee made in this conversation?"""
        return any(path in m["files"] for m in self._all("select files from messages where room=?", room))

    def asks(self, eid: str, after: int = 0) -> list:
        return self._all(self.ASKED + "and message>? order by id", eid, after)

    def open_for(self, eid: str, room: str) -> list:
        """The open questions about what somebody in this conversation asked for."""
        return [r["id"] for r in self._all("select id, call from asks where employee=? and status='open' and call!=''", eid) if (json.loads(r["call"])[1] or {}).get("room") == room]

    def answer(self, n: int, status: str) -> None:
        self._do("update asks set status=?, answered=? where id=? and status='open'", status, time.time(), n)

    # ---- the conversation ----

    # A room, or "" for the private one of whoever opened the company: the person the employee works for.
    WHOSE = "coalesce(nullif(?,''),(select account from employees where id=?))"

    def say(self, eid: str, who: str, text: str, status: str = "done", channel: str = "web", writer: str = "", room: str = "") -> int:
        return self._do("insert into messages(employee,who,text,status,channel,created,writer,room) values(?,?,?,?,?,?,?," + self.WHOSE + ")",
                        eid, who, text, status, channel, time.time(), writer, room, eid).lastrowid

    def finish(self, mid: int, text: str, status: str = "done", did: list = (), files: list = ()) -> None:
        self._do("update messages set text=?, status=?, did=?, files=? where id=?", text, status,
                 json.dumps(list(did), ensure_ascii=False), json.dumps(list(files), ensure_ascii=False), mid)

    def messages(self, eid: str, after: int = 0, limit: int = 200, room: str = None) -> list:
        """room: one conversation. None is all of them, which nobody gets to see."""
        if room is None:
            return self._all("select * from (select * from messages where employee=? and id>? order by id desc limit ?) order by id", eid, after, limit)
        return self._all("select * from (select * from messages where employee=? and id>? and room=" + self.WHOSE + " order by id desc limit ?) order by id", eid, after, room, eid, limit)

    def saw(self, person: str, eid: str, room: str) -> None:
        """This person has this conversation in front of them. What is still being written they have not read."""
        here = "from messages where employee=? and room=?"
        last = self._one(f"select coalesce((select min(id)-1 {here} and status='typing'), (select max(id) {here}), 0) as n", eid, room, eid, room)["n"]
        self._do("insert into seen(person,employee,room,last) values(?,?,?,?) on conflict(person,employee,room) do update set last=excluded.last where excluded.last>last", person, eid, room, last)

    def lasts(self, eid: str) -> dict:
        """The last thing said in every conversation."""
        return {m["room"]: m for m in self._all("select room,id,who,writer,created,substr(text,1,400) as text from messages where id in "
                                                "(select max(id) from messages where employee=? and status='done' and text!='' group by room)", eid)}

    def unseen(self, eid: str, person: str, name: str) -> set:
        """The conversations with something new for this person: in their own what the employee wrote, unless it was on WhatsApp, where they read it;
        in another one what somebody else asked."""
        return {r["room"] for r in self._all("select distinct m.room from messages m left join seen s on s.person=? and s.employee=m.employee and s.room=m.room "
                                             "where m.employee=? and m.status='done' and m.id>coalesce(s.last,0) and case when m.room=? then m.who='employee' and m.channel!='whatsapp' "
                                             "else m.who='person' and m.writer!=? end", person, eid, person, name)}

    def message(self, eid: str, mid: int):
        return self._one("select * from messages where employee=? and id=?", eid, mid)

    def look_for(self, eid: str, room: str, words: list, leave: tuple, most: int = 12) -> list:
        """The messages of one conversation with these words in them, those with most of them first."""
        hits = " + ".join("(instr(lower(text), lower(?)) > 0)" for _ in words)
        found = self._all(f"select * from (select *, {hits} as hits from messages where employee=? and room=" + self.WHOSE + " and status='done' "
                          f"and channel not in ({','.join('?' * len(leave))})) where hits>0 order by hits desc, id desc limit ?", *words, eid, room, eid, *leave, most)
        return sorted(found, key=lambda m: m["id"])

    def on_whatsapp(self, eid: str, mid: int, wa: str) -> None:
        """wa: what this message is called there."""
        self._do("update messages set wa=? where employee=? and id=?", wa, eid, mid)

    def mark(self, eid: str, mid: int, emoji: str) -> None:
        """The emoji the other side put on a message; "" takes it off."""
        self._do("update messages set mark=? where employee=? and id=?", emoji, eid, mid)

    def asked_by(self, eid: str, mid: int) -> int:
        """The message that this one answers."""
        return self._one("select coalesce(max(id),0) as n from messages where employee=? and id<? and who='person' and room=(select room from messages where id=?)", eid, mid, mid)["n"]

    def marked(self, eid: str, room: str, until: int) -> list:
        return self._all("select * from messages where employee=? and room=" + self.WHOSE + " and id<=? and mark!='' order by id desc limit 10", eid, room, eid, until)

    def known_as(self, eid: str, room: str, wa: str):
        return self._one("select * from messages where employee=? and room=" + self.WHOSE + " and wa=? and wa!=''", eid, room, eid, wa)

    def wait(self, eid: str, text: str, channel: str, writer: str = "", room: str = "", person: str = "", wa: str = "") -> int:
        """A message for an employee who is still busy with the last one."""
        return self._do("insert into waiting(employee,text,channel,created,writer,room,person,wa) values(?,?,?,?,?," + self.WHOSE + "," + self.WHOSE + ",?)",
                        eid, text, channel, time.time(), writer, room, eid, person, eid, wa).lastrowid

    def waiting(self, eid: str = "") -> list:
        return self._all("select * from waiting where employee=? or ?='' order by id", eid, eid)

    def wait_no_more(self, eid: str, n: int) -> None:
        self._do("delete from waiting where employee=? and id=?", eid, n)

    # ---- nights ----

    def begin_night(self, eid: str) -> int:
        return self._do("insert into nights(employee,status,started) values(?,?,?)", eid, "asleep", time.time()).lastrowid

    def end_night(self, nid: int, status: str, report: dict, before: dict = None) -> None:
        self._do("update nights set status=?, report=?, before=?, ended=? where id=?", status,
                 json.dumps(report, ensure_ascii=False), json.dumps(before or {}, ensure_ascii=False), time.time(), nid)

    def nights(self, eid: str) -> list:
        return self._all("select * from nights where employee=? order by id desc", eid)

    def used(self, eid: str, kind: str, tokens_in: int, tokens_out: int) -> None:
        self._do("insert into usage(employee,kind,tokens_in,tokens_out,created) values(?,?,?,?,?)", eid, kind, tokens_in, tokens_out, time.time())

    def after_restart(self) -> None:
        """What was under way when the portal stopped did not finish; say so instead of waiting forever."""
        self._do("update messages set status='failed' where status='typing'")
        self._do("update asks set status='late' where status='open' and call=''")
        self._do("update nights set status='failed', ended=? where status='asleep'", time.time())
        for a in self._all("select id, website from accounts where website like '%\"reading\"%'"):
            if a["website"].get("status") == "reading":
                self.put_site(a["id"], {**a["website"], "status": "failed", "error": "Something went wrong. Try again."})
        self._do("update employees set status='failed', error='The portal restarted while writing the files.' "
                 "where status='writing'")
