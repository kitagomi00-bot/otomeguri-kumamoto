#!/usr/bin/env python3
"""Read-only monitoring of public URLs; no credentials or deploy operations."""
import json, os, time, urllib.request, urllib.parse, urllib.error, ssl
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
import xml.etree.ElementTree as ET
SITES={"kumamoto":"https://kumamoto.otomeguri-kaitori.com","kitakyushu":"https://kitakyushu.otomeguri-kaitori.com"}
ROUTES=["/","/instruments/","/manufacturers/","/model-search/","/instruments/pa-speakers/","/instruments/electronic-drums/","/robots.txt","/sitemap.xml"]
class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.h1=0; self.title=False; self.title_parts=[]; self.canonical=[]; self.robots=[]; self.description=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="h1": self.h1+=1
        if tag=="title": self.title=True
        if tag=="link" and "canonical" in (a.get("rel") or "").lower().split(): self.canonical.append(a.get("href"))
        if tag=="meta":
            n=(a.get("name") or "").lower()
            if n in ("robots","googlebot"): self.robots.append(a.get("content") or "")
            if n=="description": self.description=bool(a.get("content"))
    def handle_endtag(self,tag):
        if tag=="title": self.title=False
    def handle_data(self,data):
        if self.title: self.title_parts.append(data)
class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        before,after=map(urllib.parse.urlsplit,(req.full_url,newurl))
        if after.scheme!="https" or after.netloc!=before.netloc: raise ValueError("cross-origin redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def probe(base,route):
    u=base+route; start=time.monotonic(); row={"route":route,"url":u,"status":"error"}
    try:
        opener=urllib.request.build_opener(SameHost(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        with opener.open(urllib.request.Request(u,headers={"User-Agent":"Otomeguri public health monitor/1.0"}),timeout=20) as res:
            data=res.read(2_000_001)
            if len(data)>2_000_000: raise ValueError("response too large")
            row.update(http=res.status,final_url=res.url,bytes=len(data),response_ms=round((time.monotonic()-start)*1000),status="ok",issues=[])
            txt=data.decode("utf-8",errors="replace")
            if route.endswith(".xml"):
                root=ET.fromstring(data); locs=[x.text for x in root.iter() if x.tag.rsplit("}",1)[-1]=="loc"]
                row.update(sitemap_type=root.tag.rsplit("}",1)[-1],sitemap_entries=len(locs))
                if not locs or any(not x or not x.startswith(base+"/") for x in locs): row["issues"].append("invalid or cross-region sitemap locations")
            elif route.endswith(".txt"):
                row["sitemap_directive"]=any(line.lower().startswith("sitemap:") and base+"/" in line for line in txt.splitlines())
                if not row["sitemap_directive"]: row["issues"].append("regional sitemap directive missing")
            else:
                p=Page(); p.feed(txt)
                row.update(h1=p.h1,title_present=bool("".join(p.title_parts).strip()),description=p.description,canonical=p.canonical)
                for val in p.robots+[res.headers.get("X-Robots-Tag","")]:
                    if "noindex" in val.lower() or "none" in val.lower().replace(","," ").split(): row["issues"].append("noindex/none")
                if p.h1!=1: row["issues"].append("H1 count not one")
                if not row["title_present"] or not p.description: row["issues"].append("missing title or description")
                if p.canonical!=[u]: row["issues"].append("canonical not exact expected URL")
            if row["issues"]: row["status"]="review"
    except Exception as e: row.update(status="error",error_type=type(e).__name__,http=getattr(e,"code",row.get("http")))
    return row
def main():
    report={"schema":1,"observed_at":datetime.now(timezone.utc).isoformat(),"scope":"public technical checks only; not indexing/ranking or real-user metrics","regions":{}}
    for region,base in SITES.items():
        report["regions"][region]=[probe(base,route) for route in ROUTES]
    out=Path("measurement-output"); out.mkdir(exist_ok=True)
    (out/"health.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    lines=["## Public site health","| Region | Route | HTTP | Result |","|---|---|---:|---|"]
    for region,rows in report["regions"].items():
        for r in rows: lines.append(f"| {region} | {r['route']} | {r.get('http') or '-'} | {r['status']} |")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write("\n".join(lines)+"\n")
    print("\n".join(lines))
    return int(any(r["status"]!="ok" for rows in report["regions"].values() for r in rows))
if __name__=="__main__": raise SystemExit(main())
