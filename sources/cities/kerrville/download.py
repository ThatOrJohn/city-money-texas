"""Read the public CivicPlus Document Center folder tree and register listings."""

import re

import requests

BASE = "https://tx-kerrville4.civicplus.com"


def documents(session):
    session.headers.update({"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"})
    session.get(BASE + "/DocumentCenter/Index/1025", timeout=60).raise_for_status()
    session.headers.update({"X-Requested-With": "XMLHttpRequest", "Referer": BASE + "/DocumentCenter/Index/1025"})

    def post(path, **body):
        response = session.post(BASE + path, json=body, timeout=60)
        response.raise_for_status()
        return response.json()

    folders = post("/admin/DocumentCenter/Home/_AjaxLoadingReact?type=0",
                   value="1025", expandTree=True, loadSource=7, selectedFolder=1025)
    for folder in folders["Data"]:
        page = post("/Admin/DocumentCenter/Home/Document_AjaxBinding?renderMode=0&loadSource=7",
                    folderId=int(folder["Value"]), getDocuments=1, imageRepo=False, renderMode=0,
                    loadSource=7, requestingModuleID=75, searchString="", pageNumber=1,
                    rowsPerPage=100, sortColumn="DisplayName", sortOrder=0)
        if len(page["Documents"]) != page["TotalCount"]:
            raise ValueError("Incomplete Kerrville register listing")
        yield from page["Documents"]


def download(directory):
    with requests.Session() as session:
        for doc in documents(session):
            name = doc["DisplayName"].strip()
            if not re.fullmatch(r"FY20[0-9]{2} Q[1-4] Check Register", name) or (directory / (name + ".xlsx")).exists():
                raise ValueError("Unexpected or duplicate Kerrville register")
            response = session.get(BASE + doc["URL"], timeout=60)
            response.raise_for_status()
            if doc["FileType"] != "xlsx" or not response.content.startswith(b"PK"):
                raise ValueError(f"Unexpected register format for {doc['DisplayName']}")
            (directory / (name + ".xlsx")).write_bytes(response.content)
