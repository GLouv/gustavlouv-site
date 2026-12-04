#!/usr/bin/env python3
"""flader-tal.py: dagligt tjek af, at open source-tallene på alle offentlige flader stadig opdaterer sig selv.
Gustav 4/12-2026: «sørg for opensource tallene altid er opdateret over alt». Kun læsning. Køres af .github/workflows/flader.yml;
rødt bliver en issue til Gustav via vagt-besked.sh («vagt roed: flader»), grønt lukker den igen.

Findes fordi (målt 4/12-2026): browsermcp.dev's daglige tal-job var rødt hver dag fra 28/11 (main var blevet beskyttet og kræver PR),
uden at nogen hørte det. Tallene i selve siden stod på 27/11. Besøgende med JavaScript så de rigtige tal; Google og link-forhåndsvisninger gjorde ikke.

Kilderne (samme som maal-tal.py): npm-hentninger i alt siden første udgivelse, GitHub-stjerner og gustavlouv.com/tal.json.
Hvad der er rødt, pr. flade:
  gustavlouv.com/tal.json   «maalt» ældre end i går (UTC): det daglige Tal-job står stille. Et npm-tal over kilden, eller stjerner,
                            der afviger med 2 eller flere: tal.json er det første tal, besøgende med JavaScript ser (siden hæver kun).
  gustavlouv.com / og /en/  siden mangler sin selvopdatering (koden, der henter /tal.json og npm), eller et npm-tal står over kilden.
                            Tallene i HTML'en må gerne være fra sidste udgivelse: besøgende får dagens tal fra tal.json og npm.
  browsermcp.dev            «data-maalt» ældre end 3 dage (jobbet committer kun, når et tal flytter sig; npm flytter sig hver dag,
                            men npm's tal kan halte et døgn eller to), npm-tallet mangler eller står over kilden, eller selvopdateringen mangler
  computermcp.dev           Last-Modified ældre end 30 timer (side-jobbet bygger hver nat), eller stjernerne afviger med 2 eller flere
  agent360.dk/browser-mcp   npm-tallet under kildens tal for 3 dage siden (siden fornyes hver 6. time) eller over kilden
Selvopdateringen genkendes på kode-linjer, ikke på ord, der også står i sidens kommentarer (review 4/12, fund 3).
Et tal over kilden er en usand påstand. Kilden måles igen, før det kaldes rødt (en ny dag hos npm midt i målingen).
Kan en flade eller kilde ikke hentes efter 3 forsøg, er det rødt («kunne ikke måles»): en vagt, der tier, når den ikke kan se, beviser intet.
Nye forsøg stopper efter FRIST_S sekunder i alt, så kørslen kan nå at skrive sine fund inden trinnets tidsloft (review 4/12, fund 7).
Ikke med: agent360.dk's Chrome-tal (butikkens eget afrundede tal, som siden selv læser), README-mærkerne (shields.io, live), og de bagte
stjerner/Chrome-brugere på gustavlouv.com og browsermcp.dev (de kan med rette falde, de står med dato, og siderne henter dem live).
Fund-linjerne bærer ingen tal, der skifter fra dag til dag, så samme fejl ikke giver en ny mail hver morgen (vagt-besked.sh sammenligner).

  python3 flader-tal.py [fund.txt]   exit 0 = alt grønt · exit 1 = rødt (fund-linjerne står i filen)
"""
import datetime, email.utils, json, os, re, sys, time, urllib.error, urllib.request

UA = {"User-Agent": "gustavlouv-flader/1.0 (+https://gustavlouv.com)", "Accept-Language": "en-US,en;q=0.9"}
PAKKER = {"browser": ("@agent360/browser-mcp", "2026-04-02", "agent360dev/browser-mcp"),
          "computer": ("@agent360/computer-mcp", "2026-09-18", "agent360dev/computerMCP")}
FLADER = {"tal": "https://gustavlouv.com/tal.json", "gl-da": "https://gustavlouv.com/", "gl-en": "https://gustavlouv.com/en/",
          "bmcp": "https://browsermcp.dev/", "cmcp": "https://computermcp.dev/", "a360": "https://www.agent360.dk/browser-mcp"}
FORSOEG = (0, 5, 15)  # sekunder før hvert forsøg
FRIST_S = 240  # efter så mange sekunder (regnet fra start) gives der ikke flere nye forsøg; hvert kald får stadig sit første
FRIST = None   # sættes af main(): time.monotonic() + FRIST_S
GL_KODE = ("hent('/tal.json')", "await hent(`https://api.npmjs.org/downloads/range/", 'data-tal="b-npm"', 'data-tal="c-npm"')
BMCP_KODE = ("hent('https://gustavlouv.com/tal.json')", "'https://api.npmjs.org/downloads/range/'", 'data-tal="npm"')


def hent(url, hoved=False, sov=time.sleep, aabn=urllib.request.urlopen, tid=time.monotonic):
    """Tekst (og Last-Modified, hvis hoved) fra url. 3 forsøg ved timeout, netfejl, 429 og 5xx; andre HTTP-fejl straks."""
    h = dict(UA)
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    sidst = None
    for vent in FORSOEG:
        if vent:
            if FRIST is not None and tid() + vent > FRIST:
                break
            sov(vent)
        try:
            with aabn(urllib.request.Request(url, headers=h), timeout=30) as r:
                s = r.read().decode("utf-8", "replace")
                return (s, r.headers.get("Last-Modified")) if hoved else s
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            sidst = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            sidst = e
    raise sidst


def heltal(s):
    """«26.084», «26,084» eller «1» -> 26084 / 1. Andet -> None."""
    s = (s or "").strip()
    return int(re.sub(r"[.,]", "", s)) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})*", s) else None


def gl_side(h):
    """gustavlouv.com (/ eller /en/): de bagte npm-tal og om selvopdateringen er der."""
    tal = {k: heltal(m) for k, m in re.findall(r'data-tal="(b-npm|c-npm)"[^>]*>([^<]*)<', h)}
    return {"b-npm": tal.get("b-npm"), "c-npm": tal.get("c-npm"), "selv": all(x in h for x in GL_KODE)}


def bmcp_side(h):
    """browsermcp.dev: bagt måledato, bagt npm-tal og om selvopdateringen er der."""
    m = re.search(r'data-maalt="(\d{4}-\d{2}-\d{2})"', h)
    n = re.search(r'<b data-tal="npm"[^>]*>([^<]*)<', h)
    return {"maalt": m.group(1) if m else None, "npm": heltal(n.group(1)) if n else None, "selv": all(x in h for x in BMCP_KODE)}


def cmcp_stjerner(h):
    m = re.search(r"<!-- STJERNER --><b>([^<]*)</b><!-- /STJERNER -->", h)
    return heltal(m.group(1)) if m else None


def a360_npm(h):
    m = re.search(r"<dt[^>]*>downloads fra npm siden april</dt><dd[^>]*>([^<]*)</dd>", h)
    return heltal(m.group(1)) if m else None


def npm_i_alt(pakke, foerste, idag, hent=hent):
    """(hentninger i alt, hentninger i alt uden de seneste 3 dage i svaret)."""
    dage, a = [], datetime.date.fromisoformat(foerste)
    while a <= idag:  # npm svarer højst 18 måneder ad gangen
        b = min(a + datetime.timedelta(days=364), idag)
        dage += json.loads(hent(f"https://api.npmjs.org/downloads/range/{a}:{b}/{pakke}"))["downloads"]
        a = b + datetime.timedelta(days=1)
    n = [x["downloads"] for x in dage]
    return sum(n), sum(n[:-3]) if len(n) > 3 else 0


def kilde(idag, hent=hent):
    """{'browser': {'npm': n, 'npm3': n, 'stj': n}, 'computer': {...}}; en kilde, der ikke svarer, står som None."""
    k = {}
    for navn, (pakke, foerste, repo) in PAKKER.items():
        d = {"npm": None, "npm3": None, "stj": None}
        try:
            d["npm"], d["npm3"] = npm_i_alt(pakke, foerste, idag, hent)
        except Exception as e:
            print(f"::warning::{navn} npm: {e!r}")
        try:
            d["stj"] = int(json.loads(hent(f"https://api.github.com/repos/{repo}"))["stargazers_count"])
        except Exception as e:
            print(f"::warning::{navn} GitHub: {e!r}")
        k[navn] = d
    return k


def over(vist, kilde_n):
    """Et vist npm-tal over kilden (0,5 % luft til en ny dag hos npm midt i målingen)."""
    return vist is not None and kilde_n is not None and vist > kilde_n * 1.005


def afviger(vist, kilde_n):
    """Stjerner: 1 fra er et døgns forsinkelse, 2 eller flere er en fejl."""
    return vist is not None and kilde_n is not None and abs(vist - kilde_n) >= 2


def dom(nu, k, f):
    """nu: datetime (UTC). k: kilde(). f: fladernes svar (None = kunne ikke hentes). Giver [(flade, 'GRØN'|'RØD', tekst)]."""
    idag = nu.date()
    ud = []

    def tilfoej(fl, fejl, ok_tekst):
        if fejl:
            ud.extend((fl, "RØD", x) for x in fejl)
        else:
            ud.append((fl, "GRØN", ok_tekst()))

    for navn in ("browser", "computer"):
        for felt, hvad in (("npm", "npm"), ("stj", "GitHub-stjernerne")):
            if k[navn][felt] is None:
                ud.append(("kilde", "RØD", f"{hvad} for {'Browser' if navn == 'browser' else 'Computer'} MCP kunne ikke måles (3 forsøg)"))
    bn, cn = k["browser"]["npm"], k["computer"]["npm"]

    t = f.get("tal")
    if t is None:
        tilfoej("gustavlouv.com/tal.json", ["kunne ikke hentes (3 forsøg)"], None)
    else:
        fejl = []
        try:
            tj = json.loads(t)
        except ValueError:
            tj = None
        try:
            maalt = datetime.date.fromisoformat(tj["maalt"])
        except (TypeError, KeyError, ValueError):
            maalt = None
        if maalt is None:
            fejl.append("har ingen gyldig «maalt»-dato")
        elif maalt < idag - datetime.timedelta(days=1):
            fejl.append(f"er målt {maalt.isoformat()}: det daglige Tal-job står stille")
        try:
            tn = {n: (int(tj[n]["npm_i_alt"]), int(tj[n]["stjerner"])) for n in ("browser", "computer")}
        except (TypeError, KeyError, ValueError):
            tn = None
        if tn is None:
            fejl.append("mangler npm- eller stjerne-tallene")
        else:
            if over(tn["browser"][0], bn) or over(tn["computer"][0], cn):
                fejl.append("et npm-tal står over npm's eget tal (usand påstand; besøgende ser det først)")
            if afviger(tn["browser"][1], k["browser"]["stj"]) or afviger(tn["computer"][1], k["computer"]["stj"]):
                fejl.append("et stjerne-tal afviger med 2 eller flere fra GitHub")
        tilfoej("gustavlouv.com/tal.json", fejl, lambda: f"målt {maalt.isoformat()} · npm {tn['browser'][0]} / {tn['computer'][0]} (kilde {bn} / {cn})")

    for nøgle, fl in (("gl-da", "gustavlouv.com/"), ("gl-en", "gustavlouv.com/en/")):
        h = f.get(nøgle)
        if h is None:
            tilfoej(fl, ["kunne ikke hentes (3 forsøg)"], None); continue
        s = gl_side(h)
        fejl = []
        if not s["selv"]:
            fejl.append("siden opdaterer ikke længere sine tal selv (koden, der henter /tal.json og npm, mangler)")
        if s["b-npm"] is None or s["c-npm"] is None:
            fejl.append("npm-tallene står ikke i siden")
        if over(s["b-npm"], bn) or over(s["c-npm"], cn):
            fejl.append("et npm-tal i siden står over npm's eget tal (usand påstand)")
        tilfoej(fl, fejl, lambda: f"selvopdatering på plads · bagt {s['b-npm']} / {s['c-npm']} (kilde {bn} / {cn})")

    h = f.get("bmcp")
    if h is None:
        tilfoej("browsermcp.dev", ["kunne ikke hentes (3 forsøg)"], None)
    else:
        s = bmcp_side(h)
        fejl = []
        try:
            bm = datetime.date.fromisoformat(s["maalt"]) if s["maalt"] else None
        except ValueError:
            bm = None
        if bm is None:
            fejl.append("siden har ingen gyldig «data-maalt»-dato")
        elif bm < idag - datetime.timedelta(days=3):
            fejl.append(f"tallene i siden er fra {bm.isoformat()}: browser-mcp's daglige tal-job (tal.yml) har ikke lagt nye tal ind siden")
        if not s["selv"]:
            fejl.append("siden opdaterer ikke længere sine tal selv (koden, der henter tal.json og npm, mangler)")
        if s["npm"] is None:
            fejl.append("npm-tallet står ikke i siden")
        elif over(s["npm"], bn):
            fejl.append("npm-tallet i siden står over npm's eget tal (usand påstand)")
        tilfoej("browsermcp.dev", fejl, lambda: f"målt {s['maalt']} · bagt npm {s['npm']} (kilde {bn})")

    c = f.get("cmcp")
    if c is None:
        tilfoej("computermcp.dev", ["kunne ikke hentes (3 forsøg)"], None)
    else:
        h, lm = c
        fejl = []
        try:
            bygget = email.utils.parsedate_to_datetime(lm) if lm else None
        except (TypeError, ValueError):
            bygget = None
        if bygget is not None and bygget.tzinfo is None:  # «-0000» eller ingen zone: læses som UTC (review 4/12, fund 8)
            bygget = bygget.replace(tzinfo=datetime.timezone.utc)
        if bygget is None:
            fejl.append("siden sendte ingen gyldig Last-Modified")
        elif nu - bygget > datetime.timedelta(hours=30):
            fejl.append(f"siden er ikke bygget siden {bygget.date().isoformat()}: det daglige side-job (computerMCP side.yml) står stille")
        st, ks = cmcp_stjerner(h), k["computer"]["stj"]
        if st is None:
            fejl.append("stjerne-tallet står ikke i siden")
        elif afviger(st, ks):
            fejl.append("stjerne-tallet i siden afviger med 2 eller flere fra GitHub")
        tilfoej("computermcp.dev", fejl, lambda: f"bygget {bygget:%Y-%m-%d %H.%M} UTC · {st} stjerner (GitHub {ks})")

    h = f.get("a360")
    if h is None:
        tilfoej("agent360.dk/browser-mcp", ["kunne ikke hentes (3 forsøg)"], None)
    else:
        n, b3 = a360_npm(h), k["browser"]["npm3"]
        fejl = []
        if n is None:
            fejl.append("npm-tallet står ikke i siden")
        elif b3 is not None and n < b3:
            fejl.append("npm-tallet er under npm's eget tal for 3 dage siden: siden fornyer ikke sine tal (hver 6. time)")
        elif over(n, bn):
            fejl.append("npm-tallet står over npm's eget tal (usand påstand)")
        tilfoej("agent360.dk/browser-mcp", fejl, lambda: f"npm {n} (kilde {bn}, for 3 dage siden {b3})")
    return ud


def main():
    global FRIST
    FRIST = time.monotonic() + FRIST_S
    fund_fil = sys.argv[1] if len(sys.argv) > 1 else None
    nu = datetime.datetime.now(datetime.timezone.utc)
    f = {}
    for nøgle, url in FLADER.items():
        try:
            f[nøgle] = hent(url, hoved=(nøgle == "cmcp"))
        except Exception as e:
            print(f"::warning::{url}: {e!r}")
            f[nøgle] = None
    k = kilde(nu.date())
    d = dom(nu, k, f)
    if any(s == "RØD" and "over npm" in t for _, s, t in d):  # en usand påstand kaldes først rød, når kilden er målt igen
        time.sleep(20)
        k2 = kilde(nu.date())
        for navn in k2:
            for felt in k2[navn]:
                if k2[navn][felt] is not None and (k[navn][felt] is None or k2[navn][felt] > k[navn][felt]):
                    k[navn][felt] = k2[navn][felt]
        d = dom(nu, k, f)
    for fl, s, t in d:
        print(f"{s:4}  {fl}: {t}")
    roede = sorted({f"{fl}: {t}" for fl, s, t in d if s == "RØD"})
    if fund_fil:
        with open(fund_fil, "a", encoding="utf-8") as fh:
            fh.writelines(x + "\n" for x in roede)
    print(f"RESULTAT: {'RØD' if roede else 'GRØN'} · {len(roede)} fund · {len(d)} punkter")
    sys.exit(1 if roede else 0)


if __name__ == "__main__":
    main()
