"""A stand-in for iFreelance's API, as its reference describes it: the names and the spelling are theirs."""
import json
import time

EMAIL, KEY = "maya@carmel.example", "api-key-123456"


class FakeBooks:
    def __init__(self):
        self.seen, self.word, self.down, self.fails, self.accept = [], "", False, {}, KEY
        self.accounts = [{"Num": "201", "Name": 'רמי לוי בע"מ', "Address": "Hazait 3", "City": "Haifa", "Zip": "", "Vatnum": "512345678", "type": "0"},
                         {"Num": "202", "Name": "Dana Cohen", "type": "0"}, {"Num": "203", "Name": "Dana Levi", "type": "0"},
                         {"Num": "301", "Name": "Medline", "type": "1"}, {"Num": "401", "Name": "Office supplies", "type": "2"}]
        self.items = [{"Num": "3608", "Account": "500", "Name": "Consulting", "Price": "500", "Vatp": "18"}, {"Num": "3609", "Account": "501", "Name": "Export", "Price": "80", "Vatp": "0"}]
        self.docs = [{"Num": "160", "Type": "5", "Date": "2026-10-01", "Customer": 'רמי לוי בע"מ', "account": "201", "Total": "1180.00", "open": True},
                     {"Num": "161", "Type": "5", "Date": "2026-11-15", "Customer": "Dana Cohen", "account": "202", "Total": "590", "open": True},
                     {"Num": "162", "Type": "5", "Date": "2026-11-16", "Customer": "Dana Cohen", "account": "202", "Total": "100", "open": False}]
        self.outcomes, self.receipts, self.sent, self.pictures = [], [], [], {}

    def did(self, what):
        return [b for w, b in self.seen if w == what]

    def __call__(self, url, body, seconds=0):
        (what, b), = json.loads(json.dumps(body)).items()
        assert url == "https://new.ifreelance.co.il/api/" + ("apiimghandle.php" if what in ("imgupload", "renameimage", "geminaupload") else "api.php")
        if self.down:
            raise TimeoutError("slow")
        self.seen.append((what, b))
        if what == "ConnectAPI":
            if (b["Name"], b["APIKey"]) != (EMAIL, self.accept):
                return b'{"Error": "Invalid username or password."}'
            self.word = f"connection-{time.time_ns()}"
            return json.dumps({"Connect": self.word}).encode()
        if b["Id"] != self.word:
            return b'{"Error": "Reconnect"}'
        fail = self.fails.pop(what, None)
        if isinstance(fail, Exception):
            raise fail
        got = {"Error": fail} if fail else getattr(self, what)(b)
        return b"" if got is None else ("\ufeff" + json.dumps(got, ensure_ascii=False)).encode()

    def GetAccounts(self, b):
        return {"Accounts": [a for a in self.accounts if a["type"] == b["Type"]]}

    def GetItems(self, b):
        return {"Items": self.items}

    def DocList(self, b):
        return {"Docs": [{f: d[f] for f in ("Num", "Date", "Customer", "Total")} for d in self.docs if d["Type"] == b["Type"] and b["Begin"] <= d["Date"] <= b["End"]
                         and b.get("Customer", d["account"]) == d["account"] and (d.get("draft", "0") == b.get("Draft", "0"))]}

    def GetOpenInvoices(self, b):
        return {"OpenInvoices": [{"docnum": int(d["Num"]), "date": "-".join(reversed(d["Date"].split("-"))), "sum": d["Total"]} for d in self.docs if d.get("open")]}

    def GetDocumentDetails(self, b):
        d = next((d for d in self.docs if d["Num"] == b["DocNum"] and d["Type"] == b["DocType"]), None)
        return {"docnum": d["Num"], "company": d["Customer"], "account": d["account"], "total": d["Total"], "comment": ""} if d else {}

    def GetMail(self, b):
        return {"Email": "rami@customer.example" if b["Docnum"] == "160" else ""}

    def ChkDoc(self, b):
        return {"Error": "The date is before the last invoice" if b["docdt"] < "2026-01-01" else 0}

    def NewAccount(self, b):
        self.accounts.append({"Num": str(900 + len(self.accounts)), "Name": b["Name"], "type": b["Type"]})
        return {"Account": int(self.accounts[-1]["Num"])}

    def NewDoc(self, b):
        name = next(a["Name"] for a in self.accounts if a["Num"] == b["Account"])
        self.docs.append({"Num": str(200 + len(self.docs)), "Type": b["Type"], "Date": b["IssueDate"], "Customer": name, "account": b["Account"], "Total": b["Total"], "open": b["DocStatus"] == "0",
                          "draft": "1" if b["DocStatus"] == "2" else "0"})
        return {"Document": b["Type"], "Number": int(self.docs[-1]["Num"])}

    def NewReceipt(self, b):
        self.receipts.append(b)
        return {"Document": 8, "Number": 70 + len(self.receipts)}

    def SetToPaid(self, b):
        next(d for d in self.docs if d["Num"] == b["DocNum"])["open"] = False

    def NewOutcome(self, b):
        self.outcomes.append({"refnum": b["Refnum"], "supplier": b["Supplier"], "suppliername": next(a["Name"] for a in self.accounts if a["Num"] == b["Supplier"]), "date": b["Date"], "total": b["Total"]})
        return {"APITransaction": 5000 + len(self.outcomes)}

    def search(self, b):
        return {"accounts": [], "docs": [], "receipts": [], "outcome": [o for o in self.outcomes if b["search"] in o["refnum"]], "search": b["search"]}

    def imgupload(self, b):
        self.pictures[b["fnamebase"]] = b["img"]
        return {"img": f"scans/{b['fnamebase']}.jpg"}

    def SendDoc(self, b):
        self.sent.append(b)
        return {"Doc": b["Docnum"], "Status": "Ok", "Num": 77}

    def GetSummery(self, b):
        return {"Summery": {"Income": "9000", "Outcome": "2500", "Customers": "1770", "Suppliers": "300", "from": b["Begin"], "to": b["End"]}}

    def VatReport(self, b):
        return {"Company": "Carmel", "incomeVat": "1620", "outcomeVat": "450", "total": "1170", "details_income": [{"secret": 1}], "html": "<b>", "pdf": "files/vat.pdf"}

    def pcn874(self, b):
        return {"sellvat": "1620", "totalvat": "1170", "url": "files/pcn874.txt"}
