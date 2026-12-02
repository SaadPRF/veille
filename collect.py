"""Collecte gratuite : lit des flux RSS, regroupe les articles par événement,
classe les événements, puis écrit docs/index.html (page) et docs/paquet.txt
(texte à coller dans Claude). Aucune IA, aucune clé d'API."""
import html, json, os, re, datetime as dt
from zoneinfo import ZoneInfo
import feedparser

HOURS = 24   # fenêtre de temps
TOP_N = 8    # nombre d'événements dans le paquet

# (nom, zone, url, niveau, angle)
# Niveau A = institution (source primaire) ou média de référence à standards éditoriaux établis
# Niveau B = média solide mais à croiser (angle local, financement, ou spécialité)
# Niveau C = ligne éditoriale marquée ou propriété liée à un État : utile pour un point de vue, jamais seul
FEEDS = [
 # --- Sources primaires (institutions)
 ("Réserve fédérale (communiqués)","us","https://www.federalreserve.gov/feeds/press_all.xml","A","institution"),
 ("BCE (communiqués)","eu","https://www.ecb.europa.eu/rss/press.xml","A","institution"),
 ("ONU Info (FR)","wd","https://news.un.org/feed/subscribe/fr/news/all/rss.xml","A","institution"),
 # --- Médias de référence
 ("BBC - World","wd","http://feeds.bbci.co.uk/news/world/rss.xml","A","public britannique"),
 ("BBC - Moyen-Orient","me","http://feeds.bbci.co.uk/news/world/middle_east/rss.xml","A","public britannique"),
 ("BBC - Europe","eu","http://feeds.bbci.co.uk/news/world/europe/rss.xml","A","public britannique"),
 ("BBC - USA","us","http://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml","A","public britannique"),
 ("BBC - Afrique","ma","http://feeds.bbci.co.uk/news/world/africa/rss.xml","A","public britannique"),
 ("BBC - Business","wd","http://feeds.bbci.co.uk/news/business/rss.xml","A","public britannique"),
 ("NYT - World","us","https://rss.nytimes.com/services/xml/rss/nyt/World.xml","A","presse américaine"),
 ("NYT - Moyen-Orient","me","https://rss.nytimes.com/services/xml/rss/nyt/MiddleEast.xml","A","presse américaine"),
 ("NYT - Europe","eu","https://rss.nytimes.com/services/xml/rss/nyt/Europe.xml","A","presse américaine"),
 ("NYT - Politics","us","https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml","A","presse américaine"),
 ("NYT - Economy","us","https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml","A","presse américaine"),
 ("The Guardian - World","eu","https://www.theguardian.com/world/rss","A","presse britannique, ligne centre-gauche"),
 ("The Guardian - Business","eu","https://www.theguardian.com/business/rss","A","presse britannique, ligne centre-gauche"),
 ("Le Monde - International","eu","https://www.lemonde.fr/international/rss_full.xml","A","presse française"),
 ("Le Monde - Politique","eu","https://www.lemonde.fr/politique/rss_full.xml","A","presse française"),
 ("Le Monde - Économie","eu","https://www.lemonde.fr/economie/rss_full.xml","A","presse française"),
 ("France 24","eu","https://www.france24.com/fr/rss","A","public français"),
 ("RFI","eu","https://www.rfi.fr/fr/rss","A","public français"),
 ("DW (FR)","eu","https://rss.dw.com/rdf/rss-fr-all","A","public allemand"),
 # --- Solides, à croiser
 ("Euronews FR","eu","https://fr.euronews.com/rss","B","européen"),
 ("CNBC","us","https://www.cnbc.com/id/100003114/device/rss/rss.html","B","marchés américains"),
 ("Médias24","ma","https://medias24.com/feed/","B","économie marocaine"),
 ("TelQuel","ma","https://telquel.ma/feed","B","magazine marocain"),
 ("Hespress FR","ma","https://fr.hespress.com/feed","B","média marocain à large audience, à croiser"),
 ("Times of Israel","me","https://www.timesofisrael.com/feed/","B","point de vue israélien"),
 ("Al Jazeera","me","https://www.aljazeera.com/xml/rss/all.xml","B","financé par l'État du Qatar"),
 ("Al-Monitor","me","https://www.al-monitor.com/rss","B","spécialisé Moyen-Orient"),
 # --- Ligne marquée : point de vue seulement
 ("Arab News","me","https://www.arabnews.com/rss.xml","C","propriété saoudienne"),
 ("Middle East Eye","me","https://www.middleeasteye.net/rss","C","ligne éditoriale marquée"),
]
W={"A":3,"B":2,"C":1}   # poids d'une source dans le classement

# Thèmes : mots-clés (minuscules) -> étiquette. Le poids sert au classement.
TOPICS = {
 "Maroc":(3,["maroc","marocain","morocco","moroccan","rabat","sahara","polisario","autonomie","bourita","mohammed vi","casablanca"]),
 "Algérie/Espagne":(2,["algérie","algeria","tebboune","sebta","ceuta","melilla","espagne","spain","feijóo","vox"]),
 "Europe":(2,["union européenne","european union","bruxelles","brussels","macron","france","allemagne","germany","merz","bce","ecb","royaume-uni","starmer"]),
 "USA":(2,["trump","washington","white house","maison-blanche","congress","congrès","fed","federal reserve","wall street","tarifs","tariff"]),
 "Israël":(2,["israël","israel","netanyahu","gaza","hamas","liban","lebanon","hezbollah","cisjordanie"]),
 "Iran":(2,["iran","iranian","téhéran","tehran","hormuz","ormuz","houthi","houthis"]),
 "Golfe":(2,["golfe","gulf","arabie saoudite","saudi","qatar","émirats","emirates","uae","bahreïn","bahrain","oman","koweït"]),
 "Économie":(1,["inflation","taux","interest rate","croissance","growth","pétrole","oil","brent","dette","debt","budget","bourse","stocks","gdp","pib","dollar","euro"]),
 "Géopolitique":(1,["ukraine","russie","russia","poutine","putin","otan","nato","chine","china","xi jinping","taïwan","taiwan","sanctions","guerre","war","cessez-le-feu","ceasefire"]),
}
STOP = set("dans pour avec sans plus cette cela leur leurs mais comme sont être avoir faire fait very that this with from have will after over into than their about les des une aux sur par ses ces était été said says".split())

def clean(t):
    return re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",html.unescape(t or ""))).strip()

def words(t):
    return {w for w in re.findall(r"[a-zà-ÿ0-9]{4,}",t.lower()) if w not in STOP}

def tags_of(text):
    low=text.lower(); out={}
    for tag,(w,kws) in TOPICS.items():
        if any(k in low for k in kws): out[tag]=w
    return out

def fetch():
    now=dt.datetime.now(dt.timezone.utc); items=[]; report=[]
    for name,zone,url,tier,angle in FEEDS:
        try:
            d=feedparser.parse(url,request_headers={"User-Agent":"Mozilla/5.0 veille-perso"})
            if not d.entries: raise ValueError("aucun article (adresse fausse ou flux vide)")
            n=0; last=None
            for e in d.entries[:40]:
                tm=e.get("published_parsed") or e.get("updated_parsed")
                when=dt.datetime(*tm[:6],tzinfo=dt.timezone.utc) if tm else now
                last=max(last,when) if last else when
                if (now-when).total_seconds()>HOURS*3600: continue
                title=clean(e.get("title",""))
                if not title: continue
                n+=1
                items.append({"source":name,"tier":tier,"zone":zone,"title":title,"link":e.get("link",""),
                              "summary":clean(e.get("summary",""))[:280],"when":when.isoformat()})
            report.append(f"OK | niveau {tier} | {name} | {n} article(s) récents | dernier : {last:%d/%m %H:%M} UTC")
        except Exception as ex:
            report.append(f"KO | niveau {tier} | {name} | {url} | {ex}")
    return items,report

def cluster(items):
    items.sort(key=lambda i:i["when"],reverse=True); groups=[]
    for it in items:
        w=words(it["title"]); placed=False
        for g in groups:
            c=w&g["words"]
            if len(c)>=3 and len(c)/max(1,min(len(w),len(g["words"])))>=0.6:
                g["items"].append(it); g["words"]|=w; placed=True; break
        if not placed: groups.append({"words":w,"items":[it]})
    for g in groups:
        srcs={i["source"] for i in g["items"]}
        text=" ".join(i["title"]+" "+i["summary"] for i in g["items"])
        g["tags"]=tags_of(text); g["sources"]=sorted(srcs)
        tiers={i["source"]:i["tier"] for i in g["items"]}
        g["tiers"]=tiers
        g["score"]=sum(W[t] for t in tiers.values())+len(g["items"])*0.3+sum(g["tags"].values())
        g["title"]=g["items"][0]["title"]
    return sorted(groups,key=lambda g:g["score"],reverse=True)

PROMPT=("Analyse ces événements avec ma grille habituelle : En clair, faits clés, contexte, acteurs et intérêts, scénarios, "
"mon avis (jugement sur les faits) et niveau de confiance (fiable / moyenne / basse). Utilise UNIQUEMENT les titres, résumés et liens ci-dessous, "
"sans recherche web. Détaille les 3 plus importants, le reste en 2 lignes. Les lettres A/B/C indiquent la fiabilité des sources (A = institution ou média de référence, B = à croiser, C = ligne marquée). Si une information ne vient que d'un titre ou d'une source, ou d'une source C, dis-le. "
"Sur les sujets de valeurs, expose les positions sans trancher. Ne donne pas de conseil financier.")

def build(groups):
    tz=ZoneInfo("Africa/Casablanca"); stamp=dt.datetime.now(tz).strftime("%d/%m/%Y %H:%M")
    top=groups[:TOP_N]; lines=[PROMPT,"",f"Paquet du {stamp} (heure du Maroc)",""]
    cards=[]
    for n,g in enumerate(top,1):
        tg=", ".join(g["tags"]) or "Autre"
        flag=" [SOURCE UNIQUE : à vérifier]" if len(g["sources"])==1 else ""
        det=", ".join(f"{k} ({g['tiers'][k]})" for k in g["sources"])
        lines.append(f"{n}. {g['title']}  [{tg}]{flag}  ({len(g['sources'])} source(s) : {det})")
        best=max(g["items"],key=lambda i:len(i["summary"]))
        if best["summary"]: lines.append(f"   Résumé : {best['summary']}")
        for it in g["items"][:3]: lines.append(f"   - {it['source']} : {it['link']}")
        lines.append("")
        links="".join(f'<li><a href="{html.escape(i["link"])}" target="_blank" rel="noopener">{html.escape(i["source"])}</a></li>' for i in g["items"][:5])
        cards.append(f'<div class="c"><div class="m">{html.escape(tg)} · {len(g["sources"])} source(s){" · source unique" if len(g["sources"])==1 else ""}</div><h3>{n}. {html.escape(g["title"])}</h3><ul>{links}</ul></div>')
    paquet="\n".join(lines)
    page=f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Veille du jour</title><style>
:root{{--bg:#faf8f4;--fg:#1c1b19;--c:#fff;--l:#e3ded4;--a:#8a3b12}}
@media(prefers-color-scheme:dark){{:root{{--bg:#171614;--fg:#ece8df;--c:#201f1c;--l:#35332e;--a:#e8a374}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 Georgia,serif}}main{{max-width:760px;margin:auto;padding:16px}}
.c{{background:var(--c);border:1px solid var(--l);border-radius:12px;padding:12px 16px;margin:12px 0}}
.m{{font:13px system-ui;color:var(--a)}}h3{{margin:.3em 0}}ul{{margin:.3em 0;padding-left:1.1em;font:14px system-ui}}
textarea{{width:100%;height:160px;box-sizing:border-box;background:var(--c);color:var(--fg);border:1px solid var(--l);border-radius:8px;padding:8px;font:13px monospace}}
button{{background:var(--a);color:var(--bg);border:0;border-radius:8px;padding:10px 16px;font:600 15px system-ui;cursor:pointer}}
</style></head><body><main><h1>Veille du jour</h1><p>Mis à jour le {stamp} (heure du Maroc).</p>
<button id="b">Copier le paquet pour Claude</button> <span id="s"></span>
<textarea id="t" readonly>{html.escape(paquet)}</textarea>{"".join(cards)}
<script>document.getElementById("b").onclick=function(){{var t=document.getElementById("t");t.select();
try{{navigator.clipboard.writeText(t.value);}}catch(e){{document.execCommand("copy");}}document.getElementById("s").textContent="Copié";}}</script>
</main></body></html>"""
    return paquet,page

def main():
    items,report=fetch(); groups=cluster(items); paquet,page=build(groups)
    os.makedirs("docs",exist_ok=True)
    open("docs/paquet.txt","w",encoding="utf-8").write(paquet)
    open("docs/index.html","w",encoding="utf-8").write(page)
    open("docs/sources.txt","w",encoding="utf-8").write("\n".join(sorted(report)))
    ko=sum(r.startswith("KO") for r in report)
    print(len(items),"articles,",len(groups),"événements,",ko,"flux en erreur sur",len(report))

if __name__=="__main__": main()
