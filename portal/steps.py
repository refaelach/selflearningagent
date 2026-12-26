"""The form of the database, and how an older one gets there.

A new table goes into SCHEMA. A new column, or anything that changes what is already written, is a new function at the end of STEPS: each runs once, in its order, and the
number of those that ran stands in the database (pragma user_version). A step that ran somewhere is never changed again: correct it with another one.
A table that holds something of an employee or a company also goes into Store.remove or Store.remove_company; tests/test_portal_steps.py looks for those that were forgotten."""
import json
import sqlite3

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
create table if not exists spent(day text not null, account text not null, employee text not null, part text not null, usd real not null, primary key(day, account, employee, part));
create table if not exists counted(employee text not null, session text not null, usd real not null, primary key(employee, session));
create table if not exists payers(id text primary key, name text not null, kind text not null default '', face integer not null default 0);
create table if not exists bills(id integer primary key autoincrement, name text not null, monthly real not null, since text not null, until text not null default '');
"""


def add(db, table: str, column: str, empty: str = "") -> None:
    if column not in [c["name"] for c in db.execute(f"pragma table_info({table})")]:
        db.execute(f"alter table {table} add column {column} text not null default '{empty}'")


def first_days(db) -> None:
    """Everything from before the steps were counted. It can meet a database of any age from then."""
    from portal.store import introduced
    if (old := [c["name"] for c in db.execute("pragma table_info(phones)")]) and "person" not in old:        # from when an employee had one phone
        db.execute("alter table phones rename to one_phone")
    seen = db.execute("select 1 from sqlite_master where name='seen'").fetchone()
    shown = db.execute("select 1 from sqlite_master where name='shown'").fetchone()
    db.executescript(SCHEMA)
    for table, column, empty in (("accounts", "about", "{}"), ("accounts", "price", ""), ("usage", "counted", "0"), ("accounts", "website", "{}"), ("accounts", "paused", ""), ("accounts", "test", ""), ("accounts", "model", ""),
                                 ("connections", "person", ""), ("connections", "tells", ""), ("accounts", "boss", ""), ("accounts", "shared", "[]"), ("employees", "skills", "[]"), ("lines", "account", ""),
                                 ("messages", "files", "[]"), ("asks", "call", ""), ("made", "name", ""), ("made", "link", ""),
                                 ("logins", "person", ""), ("messages", "writer", ""), ("waiting", "writer", ""), ("messages", "room", ""), ("waiting", "room", ""),
                                 ("waiting", "person", ""), ("planned", "room", ""), ("planned", "goes", "[]"), ("circles", "person", ""), ("circles", "name", ""), ("circles", "kind", "group"), ("circles", "phone", ""), ("employees", "strangers", "1"), ("news", "room", ""), ("lines", "own", ""), ("lines", "ref", ""), ("people", "role", "admin"),
                                 ("invites", "role", "admin"), ("people", "phone", ""), ("people", "title", ""), ("invites", "phone", ""), ("messages", "wa", ""), ("messages", "mark", ""), ("waiting", "wa", ""), ("going", "react", ""), ("going", "message", "0")):
        add(db, table, column, empty)
    db.execute("update lines set account=(select account from employees where id=employee) where account='' and exists(select 1 from employees where id=employee)")
    # Whoever opened a company is its first person, under the company's own id. So were all those from before there were more.
    db.execute("insert or ignore into people(id,account,email,password,created) select id,id,email,password,created from accounts")
    # The name of that person used to stand in what the company told about itself. It belongs to them, on the Users page.
    for a in db.execute("select a.id, a.about from accounts a join people p on p.id=a.id where p.name='' and a.about like '%\"you\"%'").fetchall():
        db.execute("update people set name=?, title=? where id=?", (*introduced(json.loads(a["about"]).get("you")), a["id"]))
    db.execute("update logins set person=account where person=''")
    # So was everything that was said, apart from the groups: each of those is a conversation of its own.
    whose = "(select account from employees where id=employee)"
    for table in ("messages", "waiting"):
        db.execute(f"update {table} set room=case when channel like 'group:%' then channel else coalesce({whose},'') end where room=''")
    db.execute(f"update planned set room=coalesce({whose},'') where room=''")
    if not seen:                               # nothing from before this was kept is new
        db.execute("insert into seen select p.id,m.employee,m.room,max(m.id) from messages m join employees e on e.id=m.employee join people p on p.account=e.account group by p.id,m.employee,m.room")
    if not shown:                              # admins were told that no other admin reads their chats: what they wrote until now stays so
        db.execute("insert into shown select p.id,m.employee,max(m.id) from messages m join people p on p.id=m.room where p.role='admin' group by p.id,m.employee")
    db.execute("update people set phone=(select p.phone from phones p where p.person=people.id and p.phone!='' limit 1) where phone='' and exists(select 1 from phones p where p.person=people.id and p.phone!='')")
    if db.execute("select 1 from sqlite_master where name='one_phone'").fetchone():
        db.execute(f"insert into phones select employee,{whose},line,chat,phone,asking,asked,owes,trouble,created from one_phone")
        db.execute("drop table one_phone")


def whose_folder(db: sqlite3.Connection) -> None:
    """The folder of one person who doesn't manage the employee (portal/folders.py, `theirs`)."""
    add(db, "folders", "person", "")


STEPS = [first_days, whose_folder]


def bring_up(db: sqlite3.Connection) -> None:
    done = db.execute("pragma user_version").fetchone()[0]
    if done > len(STEPS):
        raise RuntimeError("This database was made by a newer version of the portal.")
    for n, step in enumerate(STEPS[done:], done + 1):
        with db:
            step(db)
            db.execute(f"pragma user_version={n}")
    db.executescript(SCHEMA)
