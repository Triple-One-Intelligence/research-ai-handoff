<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Research AI — Pipeline-stappen en gebruik per pipeline

Dit document beschrijft herbruikbare bouwstenen voor prompt-pipelines: wat elke stap doet, welke invoer/uitvoer daarbij hoort, en in welke pipelines de stap voorkomt.

## Terminologie

- “Pipeline”: één gebruikersactie (knop of flow) die data ophaalt, een
  gebruikers-prompttekst voor het taalmodel opbouwt, en het antwoord streamt.
- “Stap-functie”: één heldere verantwoordelijkheid (ophalen, filteren,
  formatteren, budgetteren, LLM-keuze). Pipelines zijn samengestelde ketens van stap-functies.
- “Samengestelde stap”: één façade (bv. **B1**) die **atomaire** substappen (bv. **B1a**, **B1b**) parallel of sequentieel uitvoert en hun resultaat **samenvoegt** tot één contextrecord voor downstream stappen (bv. **B3**).
- “Entiteit”: een persoon of een organisatie in het portaal.

## Format-conventies (voor invoer/uitvoer in dit document)

- **string**: platte Unicode-tekst (UTF-8), vaak meerdere regels met `\n`.
- **int | null**: geheel getal of “geen waarde” (in JSON: `null`; in Python: `None`).
- **bool**: `true` / `false`.
- **lijst[T]**: geordende reeks (implementatie: meestal Python `list`; in JSON: `[ ... ]`).
- **dict**: associatieve mapping sleutel → waarde (JSON-object `{ ... }`).
- **tuple(A, B)**: vast paar twee waarden op vaste positie (geen benoemde velden).
- **EntityRef**: `{ "id": "<string>", "type": "person" | "organization", "label": "<weergavenaam>" }` — zelfde draagwijdte als `PipelineRequest.entity` in de Research AI API (`app/schemas/ai.py`).
- **Publication (genormaliseerd)**: object na `format_publications`; velden `doi` (string), `title` (string | null), `year` (int | null), `category` (string | null), `versions` (lijst dict’s | null) met per versie o.a. `doi`, `year`, `category`.
- **PublicationRow (rauw)**: `dict[str, Any]` per rij uit Neo4j/repository vóór normalisatie — zelfde informatie als Publication maar ruwe types/keys uit de query (`Any` = willekeurig JSON-serialiseerbaar type).
- **LLMOptions**: dict compatibel met Ollama `options`, o.a. `temperature`, `top_k`, `num_predict`, `num_ctx` (zie `LLMOptions` in `app/schemas/ai.py`).
- **SSE / HTTP**: streamingantwoord als `text/event-stream` met `data: {json}\n\n`-frames; niet als één JSON-body.
- **Implementatie (API)**: alle actieve pipelines worden uitsluitend via het package `app.pipelines` uitgevoerd. De FastAPI-router `app.routers.pipeline` exposeert `POST /pipeline/{pipeline_type}` (achter de reverse-proxy meestal onder het prefix `/api`); per verzoek wordt een pipeline-registry opgebouwd en het antwoord in twee fasen gestreamd (volledig antwoord + optionele puntsamenvatting), conform stap F3 in deze specificatie.

## Leeswijzer

- **Sectie 1** — Alle stap-functies op code-naam, met doel, **Invoer**, **Uitvoer** en pipeline-gebruik. Graaf-context voor personen/organisaties: atomaire stappen **B1a/B1b** en **B2a/B2b**; samengevoegde façades **B1** en **B2**.
- **Sectie 2** — Per pipeline de volgorde van stappen (verwijzing naar de codes uit sectie 1); dataformaten zijn steeds zoals in sectie 1 beschreven.


## Sectie 1 — Stap-functies (code, doel, I/O, gebruik in pipelines)

Graaf-context: **B1a** en **B1b** zijn atomaire reads voor personen; **B1** voegt ze samen tot `PersonGraphContext`. **B2a** en **B2b** zijn atomaire reads voor organisaties; **B2** voegt ze samen tot `OrganizationGraphContext`. **B3** rendert een van die records naar prompttekst.


### A1 — fetchPublicationsForEntity

**Doel**
  Haalt uit de kennisgraaf alle publicaties op die aan de gekozen entiteit
  hangen: voor een persoon de publicaties waar die auteur op staat, voor een
  organisatie de publicaties die aan die organisatie gekoppeld zijn. Sorteervolgorde
  en limiet bepalen hoeveel resultaten en in welke volgorde ze terugkomen. Jaarfilters
  beperken de set tot het venster dat de gebruiker in de UI ziet.

**Invoer**
  - **entity_id**: string — graph-primary key van persoon of organisatie.
  - **entity_type**: `"person"` | `"organization"`.
  - **query_parameters** (dict of vast parameterobject), o.a.:
      `"sort"`: string — bv. `"year_desc"` (implementatie in repository).
      `"limit"`: int — maximum aantal rijen.
      `"year_from"`, `"year_to"`: int | null — optioneel jaarvak.
      `"dedup_year_fallback"`, `"year_fallback"`: string — sorteer-/dedup-hulp voor ontbrekend jaar.
      `"cursor_*"`: string | null — keyset-paginering (cursor_has_year, cursor_year, …) als de UI pagina’s opvraagt.

**Uitvoer**
  - **publication_rows**: `lijst[PublicationRow]` — elke rij een **dict** met door Cypher
    gekozen keys (minimaal o.a. `doi`; verder o.a. `title`, `year`, `category`, `versions`
    afhankelijk van query). Nog **geen** Pydantic-`Publication`-objecten.

**Gebruik in pipelines**
  - Bijna elke pipeline die publicaties uit de graaf nodig heeft (layman, NWO-CV,
    recent, thema’s, tops, …).


### A2 — formatPublicationRows

**Doel**
  Zet repository-rijen om naar één intern, stabiel publicatiemodel (DOI, titel,
  jaar, categorie, versies). Daarna kunnen alle andere stappen hetzelfde type
  data consumeren zonder Neo4j-specifieke details te kennen.

**Invoer**
  - **publication_rows**: `lijst[PublicationRow]` — zie A1-uitvoer.

**Uitvoer**
  - **publications**: `lijst[Publication]` — Pydantic-`Publication`-objecten (serialiseerbaar
    naar JSON met keys `doi`, `title`, `year`, `category`, `versions`). Dit is het
    **vaste interne model** voor alle volgende stappen in dit document.

**Gebruik in pipelines**
  - Direct na elke A1-aanroep voordat abstracten of evidence-blokken worden gebouwd.


### A3 — collectDoiUniverse

**Doel**
  Verzamelt alle DOI’s die nodig zijn om abstracten op te halen: de
  representatieve DOI per publicatie plus DOI’s van samengevoegde versies
  (preprint vs journal). Zo kan een abstract die alleen op een variant staat
  alsnog bij de getoonde publicatie horen.

**Invoer**
  - **publications**: `lijst[Publication]` — zie A2-uitvoer.

**Uitvoer **
  - **doi_list**: `lijst[string]` — DOI’s in willekeurige volgorde; **uniekheid** wordt
    afgedwongen door de implementatie (set → list). Bevat representatieve DOI plus alle
    `versions[].doi` waar aanwezig.

**Gebruik in pipelines**
  - Voor A4, telkens wanneer abstracten batch-geladen worden na een genormaliseerde set.


### A4 — fetchAbstractsByDoi

**Doel**
  Haalt voor een batch DOI’s de bijbehorende abstractteksten op — in de huidige
  implementatie via **Neo4j** 

**Invoer**
  - **doi_list**: `lijst[string]` — zie A3-uitvoer.

**Uitvoer**
  - **abstracts_by_doi**: `dict[string, string]` — sleutel = DOI (exact zoals in DB),
    waarde = volledige abstracttekst of lege string als niet gevonden.
    Voorbeeld:
      `{ "10.1234/example": "Background: ... Methods: ..." }`

**Gebruik in pipelines**
  - Altijd gekoppeld aan A3; invoer-DOI’s moeten exact matchen met keys in de store.


### A5 — attachAbstractsToPublications

**Doel**
  Koppelt abstracten terug aan elke publicatie, inclusief “abstract staat op
  andere versie-DOI” door alle versie-DOI’s te proberen. Voorkomt lege
  abstracten in de prompt terwijl de data wél ergens bestaat.

  Extra: filtert “titel-als-abstract”-waarden weg. Sommige bronnen
  (Pure, Zenodo, …) vullen `pub.abstract` met de titel wanneer er geen echte
  abstract is. Wanneer `abstract` (case-insensitive, getrimd) gelijk is aan de
  titel, behandelt A5 het als ontbrekend (`resolved_abstract = ""`), zodat de
  prompt geen redundante `Abstract: <titel>`-regel krijgt en `abstract_present`
  in de debug-uitvoer eerlijk `false` is.

**Invoer**
  - **publications**: `lijst[Publication]`.
  - **abstracts_by_doi**: `dict[string, string]` — zie A4-uitvoer.

**Uitvoer**
  - **publications_with_abstract**: logisch `lijst` van items met minstens:
      `publication`: hetzelfde veldenpatroon als **Publication**, plus
      `resolved_abstract`: **string** — samengevoegd resultaat van lookup op `doi`
      en eventueel op `versions[].doi`; leeg (`""`) wanneer er geen abstract is
      gevonden óf wanneer de gevonden waarde gelijk is aan de titel.
    (In code kan dit een uitbreiding op `Publication` zijn of een apart recordtype;
     voor de prompt telt alleen de uiteindelijke `resolved_abstract`.)

**Gebruik in pipelines**
  - Voor C4 wanneer items `Publication` + resolved abstract gebruiken; na A4 op dezelfde DOI-set.
  - Dezelfde titel-als-abstract-filter wordt door **C4** opnieuw toegepast op het
    vector-pad (`SimilarPublication` / dict), want die items komen rechtstreeks uit
    de Neo4j vector-index en passeren A5 niet.


### A6 — deduplicatePublicationsByNormalizedTitle

**Doel**
  Verwijdert bijna-dubbele titels (zelfde titel, andere jaar/DOI-variant) zodat
  het model geen schijnbaar dubbele lijst krijgt en geen jaartallen gaat
  “hallucineren” bij lange metadata-lijsten.

**Invoer**
  - **publications**: `lijst[Publication]` — typisch al gesorteerd op jaar (nieuwste eerst).

**Uitvoer**
  - **publications_deduped**: `lijst[Publication]` — zelfde type als invoer; volgorde
    behouden behalve dat items met **genormaliseerde titel** (trim + lower case) die al
    gezien is, worden overgeslagen (eerste blijft staan).


### B1a — fetchPersonAffiliations

**Doel**
  Haalt **alleen** de organisaties op die in de kennisgraaf aan **één persoon** als
  affiliatie hangen. Geen medeauteurs, geen publicaties — één atomaire graaf-query.

**Invoer**
  - **person_id**: string.
  - **query_parameters**: dict — o.a. sortering op naam (`name_asc` / `name_desc`),
    `limit`: int, optioneel keyset-cursors en naamfilter (conform repository-contract).

**Uitvoer**
  - **affiliations_rows**: `lijst[dict]` — per rij minimaal `"organization_id"`, `"name"`.

**Gebruik in pipelines**
  - Afzonderlijk aanroepbaar als een pipeline **alleen** affiliaties nodig heeft (zonder
    top-collaborators).
  - In de standaardketen als substap van **B1**, parallel met **B1b**.


### B1b — fetchPersonTopCollaborators

**Doel**
  Haalt **alleen** de belangrijkste **medeauteurs** van een persoon op, met een
  meetbare band (typisch: aantal **gedeelde publicaties**), aflopend gesorteerd en
  begrensd door `limit`. Geen affiliaties — één atomaire graaf-query.

**Invoer**
  - **person_id**: string.
  - **limit**: int — maximum aantal collaborators in het resultaat.
  - **exclude_categories** (optioneel): tuple of lijst string — publicatietypes uitsluiten
    indien het datamodel dat ondersteunt.

**Uitvoer**
  - **collaborators_rows**: `lijst[dict]` — per rij minimaal `"rawName"`, `"sharedPubs"` (int).

**Gebruik in pipelines**
  - Afzonderlijk aanroepbaar als een pipeline **alleen** top-collaborators nodig heeft.
  - In de standaardketen als substap van **B1**, parallel met **B1a**.


### B1 — fetchPersonGraphContext *(samengesteld)*

**Doel**
  **Facade / orchestratie:** voert **B1a** en **B1b** parallel uit (`B1a || B1b`),
  voegt beide resultaten samen tot één **`PersonGraphContext`** zonder extra
  businesslogica. Downstream stappen (zoals **B3**) spreken alleen **B1** aan.

**Invoer**
  - **person_id**: string.
  - **limits**: dict — o.a. `"affiliations_limit"`: int (doorgeven aan B1a),
    `"collaborators_limit"`: int (doorgeven aan B1b); overige sleutels volgens product.

**Uitvoer**
  - **PersonGraphContext**: dict met exact de samengevoegde velden:
      `"affiliations_rows"`: uitvoer van **B1a** (kan lege lijst zijn).
      `"collaborators_rows"`: uitvoer van **B1b** (kan lege lijst zijn).


### B2a — fetchOrganizationMembers

**Doel**
  Haalt **alleen** de **leden** van één organisatie op (personen die aan die eenheid
  gekoppeld zijn). Geen gerelateerde andere organisaties — één atomaire graaf-query.

**Invoer**
  - **organization_id**: string.
  - **query_parameters**: dict — o.a. naam-sortering, `limit`: int, optioneel cursors
    en naamfilter (conform repository-contract).

**Uitvoer**
  - **members_rows**: `lijst[dict]` — per rij o.a. `"author_id"`, `"rawName"`.

**Gebruik in pipelines**
  - Afzonderlijk aanroepbaar als alleen een ledenlijst nodig is.
  - In de standaardketen als substap van **B2**, parallel met **B2b**.


### B2b — fetchOrganizationRelatedOrganizations

**Doel**
  Haalt **alleen** andere organisaties op die met de gekozen eenheid verbonden zijn
  via **gedeelde leden** (gerelateerde organisaties), met een metric (typisch:
  `sharedMembers`), gesorteerd en begrensd. Geen ledenlijst — één atomaire graaf-query.

**Invoer**
  - **organization_id**: string.
  - **limit**: int — maximum aantal gerelateerde organisaties.

**Uitvoer**
  - **related_orgs_rows**: `lijst[dict]` — per rij minimaal `"name"`, `"sharedMembers"` (int).

**Gebruik in pipelines**
  - Afzonderlijk aanroepbaar als alleen org-org-relaties (gedeelde leden) nodig zijn.
  - In de standaardketen als substap van **B2**, parallel met **B2a**.


### B2 — fetchOrganizationGraphContext *(samengesteld)*

**Doel**
  **Facade / orchestratie:** voert **B2a** en **B2b** parallel uit (`B2a || B2b`),
  voegt beide resultaten samen tot één **`OrganizationGraphContext`**.

**Invoer**
  - **organization_id**: string.
  - **limits**: dict — o.a. limiet voor leden (B2a) en voor gerelateerde orgs (B2b).

**Uitvoer**
  - **OrganizationGraphContext**: dict met:
      `"members_rows"`: uitvoer van **B2a**.
      `"related_orgs_rows"`: uitvoer van **B2b**.


### B3 — renderGraphContextSections

**Doel**
  Maakt leesbare tekstsecties (kop + bullets) voor in de gebruikers-prompt,
  met vaste sectiekoppen en geen vrije interpretatie — alleen formatteren.

**Invoer**
  - **graph_context**: `PersonGraphContext` (na **B1**) | `OrganizationGraphContext` (na **B2**).
  - **labels**: object met vaste **string**-koppen (bv. `"Known affiliations:"`, …),
    zelfde rol als `LABELS` in code.
  - **language**: string — bv. `"en"` | `"nl"` (nu vooral voor toekomstige lokalisatie
    van koppen; huidige LABELS kunnen Engels blijven).

**Uitvoer**
  - **sections**: `lijst[string]` — elke string is één blok **platte tekst** met
    kopregel + `\n` + bulletregels (`"  - ..."`). Lege bronnen leveren geen sectie op.


### C1 — decideRetrievalStrategy

**Doel**
  Kiest **één** retrieval-modus (graaf alles-meenemen, graaf recent, vector op thema,
  vector + HyDE, …) zodat pipelines dezelfde vertakking niet overal dupliceren.

**Invoer**
  - **publication_count**, **graph_first_threshold** (nu gelijk aan de layman-pub-pool,
    **40**, voor layman / NWO-CV en vergelijkbare samenvattingen),
    **topic** (leeg = geen thema; in code: `topic_hint` bij layman, `topic` bij recent).
  - **pipeline_flags**: optioneel; o.a. `force_vector` nog **niet** overal actief.

**Uitvoer**
  - **strategy**: `"graph_first"` | `"vector_hyde"` | `"vector_hyde_topic"` |
    `"vector_topic"` | `"graph_recent"` | `"vector_topic_fallback_graph"` |
    `"topic_mined"`.

**Beslisschema** — *zelfde waarden, twee contexten; eerst de juiste kolom kiezen.*

```
Layman / NWO-stijl CV          T = graph_first_threshold
─────────────────────────────────────────────────────────
geen topic, count ≤ T   →  graph_first              (alle pubs+abstracts uit graaf)
geen topic, count > T   →  topic_mined              (T1/T2 over PUBLICATION_POOL_LIMIT;
                                                     union supporting_doc_indices)
wel topic, vector hits  →  vector_topic             (G1 vector-filter over de pub-set;
                                                     ongeacht count)
wel topic, vector 0 hits → vector_topic_fallback_graph (kop van pub-pool + "geen
                                                     thema-match"-clausule)

CV: dezelfde tabel als layman; CV erft het topic-pad ongewijzigd.

Recente publicaties
───────────────────
geen topic                    → graph_recent              (graaf, jaar ↓)
wel topic, vector heeft hits  → vector_topic              (thema = query; geen HyDE)
wel topic, vector 0 hits  → vector_topic_fallback_graph  (fallback graaf; geen lege prompt)
```

**Operationeel — narrative profile / debug**

- **Layman** (`/pipeline/laymansummary`) en **NWO-CV** (`/pipeline/cv`) delen dezelfde
  retrieval-keten; beide honoreren het topicveld via G1 + E2 hint-clausule.
- Zet **`PIPELINE_DEBUG=1`** (API-config) om in het eerste SSE-frame o.a. `vector_audit`
  (per DOI: `kept` / `dropped_score` / …) en `retrieval_strategy` te zien wanneer je wilt
  verifiëren waarom het vector-pad nog steeds draait (bv. >40 publicaties in de graaf-query).

**Strategiewaarden**

| Waarde | Wat het doet |
|--------|----------------|
| `graph_first` | Volledige pub-set uit graaf; geen vector/HyDE. |
| `vector_hyde` | HyDE als embedding-hulp; top-K semantisch i.p.v. alles (niet meer layman/CV zonder topic). |
| `topic_mined` | T1/T2 over brede pool; evidence = union van supporting_doc_indices uit top-thema's. |
| `vector_hyde_topic` | Zelfde, HyDE expliciet op thema gericht. |
| `vector_topic` | Alleen thema embedden; scherpe query. |
| `graph_recent` | Graaf gesorteerd op recentheid, geen semantiek. |
| `vector_topic_fallback_graph` | Thema vond niets; toch echte pubs tonen. |



### C2 — generateHydeHypotheticalAbstract

**Doel**
  Laat een klein LLM een korte fictieve abstract schrijven die alleen als
  embedding-query dient (HyDE). Verbeterde recall bij semantische zoektocht.
  Kan worden gevoed met recente titels als woordenschat-anker of met een
  onderwerp-string als de gebruiker een thema ingeeft.

**Invoer**
  - **language**: string — `"en"` | `"nl"`.
  - **entity**: **EntityRef** — voor type/label in HyDE-sjabloon.
  - **hyde_prompt**: string — volledige vraag of pipeline-instructie die de HyDE moet
    imiteren als hypothetisch paper (of rechtstreeks het thema als embedding-seed).
  - **context_titles**: `lijst[string]` | null — recente titels (max N) als woordenschat-anker.

**Uitvoer**
  - **hyde_text**: string — één doorloopende alinea (doel ~80–120 woorden), **geen**
    markdown-koppen; alleen bedoeld als tussenproduct voor embedding.


### C3 — vectorRetrievePublications

**Doel**
  Embedt een query (thema, HyDE-tekst, of combinatie volgens productregels) en
  haalt de top-K meest gelijkenis-publicaties die aan de entiteit gekoppeld
  zijn, eventueel met jaarfilters. Levert titel/jaar/abstract/score voor de prompt.

**Invoer**
  - **query**: string — embedding-tekst (thema, HyDE-output, of combinatie).
  - **entity**: **EntityRef** — beperkt zoekruimte tot publicaties gekoppeld aan deze entiteit.
  - **language**: string.
  - **top_k**: int.
  - **hyde_text**: string | null — optioneel mee te embedden volgens AI-service.
  - **year_from**, **year_to**: int | null.

**Uitvoer**
  - **similar_publications**: `lijst[dict]` — elke dict minimaal:
      `"doi"`: string, `"title"`: string | null, `"year"`: int | null,
      `"category"`: string | null, `"abstract"`: string | null, `"score"`: float | null.
    Dit is het veldenmodel dat `publicationsToEvidenceBlocks` (C4) verwacht.


### C4 — publicationsToEvidenceBlocks

**Doel**
  Zet publicaties (graaf of vector) om naar gestructureerde “kern + abstract”
  paren voor token-budgettering: kern bevat DOI/titel/jaar/categorie; abstract
  wordt afgekapt op een maximum zodat lange methodesecties de context niet vullen.

**Invoer**
  - **items**: óf `lijst` van records met het veldenpatroon van **Publication** plus een
    stringveld `resolved_abstract` (na A5), óf `lijst[dict]` zoals C3-uitvoer (`doi`,
    `title`, `year`, `category`, `abstract`). Elk item moet doi/titel/jaar/categorie +
    abstract (string, mag leeg) leveren.

**Uitvoer (type + format)**
  - **evidence_tuples**: `lijst[tuple(string, string)]` — voor elke publicatie exact één paar:
      `(core_text, abstract_text)` waarbij:
        - `core_text`: platte tekstregels, bv. `"DOI: ...\nTitle: ...\nYear: ..."`.
        - `abstract_text`: `"Abstract: ..."` of lege string als geen abstract.
    Abstracten kunnen hier al op **max. tekenlengte** zijn afgekapt (woordgrens + `…`).

  Voor het vector-pad (`SimilarPublication` / dict) past C4 dezelfde
  titel-als-abstract-filter toe als **A5**: als `abstract` (case-insensitive,
  getrimd) gelijk is aan de titel, wordt `abstract_text` leeg en verschijnt er
  geen `Abstract: <titel>`-regel in de prompt.

**Gebruik in pipelines**
  - Alle synthese-pipelines met genummerde “Document [n]”-blokken in de prompt.

### D1 — computeDataBudget

**Doel**
  Berekent hoeveel “ruimte” er in de prompt overblijft voor data na entiteit,
  instructies en taalregels — uitgedrukt in tokens (benadering). Voorkomt dat
  context de context window breekt.

**Invoer**
  - **entity**: **EntityRef** — bepaalt mee de beschikbare context-window en overhead.
  - **pipeline_instruction**: string — volledige instructietekst voor deze pipeline
    (voor tokenschatting: `chars / 4` of echte tokenizer indien beschikbaar).

**Uitvoer**
  - **data_budget_tokens**: int — geschat maximaal aantal **tokens** voor alle
    datasecties (publicaties, ranked lijsten, …) vóór definitieve fit (D3/D9).

**Gebruik in pipelines**
  - Alle pipelines die lange lijsten of documentblokken invoegen.


### D2 — reserveBudgetForGraphSections

**Doel**
  Trekt het tokenvolume van vaste graafsecties af van het totaalbudget zodat
  publicatieblokken alleen het resterende deel gebruiken. Zo blijven de **door B3
  gerenderde graafsecties** (affiliaties/collaborators bij een persoon, leden/gerelateerde
  organisaties bij een organisatie) zichtbaar en worden docs pas daarna ingekort.

**Invoer**
  - **total_budget_tokens**: int — uitvoer van D1.
  - **graph_sections_text**: string — `\n\n`-samenvoeging van alle strings uit B3’s
    `sections` (kan lege string zijn).

**Uitvoer**
  - **publication_budget_tokens**: int — `max(0, total_budget_tokens - estimate_tokens(graph_sections_text))`.



### D3 — fitPublicationsToBudget

**Doel**
  Past de lijst documentblokken aan binnen het restbudget door abstracts te
  strippen en zo nodig hele publicaties te laten vallen — deterministisch en
  voorspelbaar voor debugging.

**Invoer**
  - **evidence_tuples**: `lijst[tuple(string, string)]` — zie C4-uitvoer.
  - **budget_tokens**: int — meestal `publication_budget_tokens` uit D2 (synthesis) of
    `data_budget_tokens` uit D1 (als er geen graafsecties zijn).

**Uitvoer**
  - **fitted_blocks**: `lijst[string]` — per overgebleven publicatie één **samengevoegde**
    string `core + "\n" + abstract` (abstract kan leeg zijn na strippen). Lijst is
    ingekort tot wat binnen `budget_tokens` past; volgorde blijft gelijk aan invoer
    zolang items niet worden gedropt.



### D4 — buildNumberedDocumentBlocks

**Doel**
  Nummeren als “Document [1]”, “Document [2]”, … zodat het systeemprompt
  inline-citaten [1] kan vragen en de frontend bronnen kan mappen.

**Invoer**
  - **fitted_blocks**: `lijst[string]` — zie D3-uitvoer (elk element = één document).

**Uitvoer**
  - **documents_block**: string — één grote tekst, blokken gescheiden door **dubbele**
    newline `\n\n`, per blok exact:
      `"Document [i]\n<inhoud van fitted_blocks[i-1]>"` met `i` 1-based oplopend.
    Voorbeeld begin:
      `Document [1]\nDOI: 10.1/x\nTitle: ...\n\nDocument [2]\n...`



### D5 — fetchRankedCollaboratingOrganizationsForPerson

**Doel**
  Haalt organisaties waarmee een persoon heeft gepubliceerd, gesorteerd op
  aantal gedeelde publicaties (ranked list voor LLM “top N”).

**Invoer**
  - **person_id**: string.
  - **limit**: int — maximaal aantal organisaties in de ranked pool.

**Uitvoer**
  - **rows**: `lijst[dict]` — aflopend op `sharedPubs`; elke dict minimaal:
      `"name"`: string, `"sharedPubs"`: int (soms extra id-velden afhankelijk van query).



### D6 — fetchRankedRelatedOrganizationsForOrganization

**Doel**
  Haalt andere organisaties die via gedeelde leden aan de eenheid hangen,
  gesorteerd op gedeelde leden.

**Invoer (type + format)**
  - **organization_id**: string.
  - **limit**: int.

**Uitvoer (type + format)**
  - **rows**: `lijst[dict]` — elke dict minimaal `"name"`: string, `"sharedMembers"`: int.


### D7 — fetchRankedCoauthorsForPerson

**Doel**
  Haalt medeauteurs van een persoon, gesorteerd op aantal gedeelde publicaties.

**Invoer**
  - **person_id**: string.
  - **limit**: int.

**Uitvoer**
  - **rows**: `lijst[dict]` — minimaal `"rawName"`: string, `"sharedPubs"`: int
    (`rawName` blijft letterlijk voor downstream `clean_name`).



### D8 — fetchRankedExternalCollaboratorsForOrganization

**Doel**
  Haalt personen die met leden van de organisatie publiceren maar zelf geen
  lid zijn — “extern” op org-niveau.

**Invoer**
  - **organization_id**: string.
  - **limit**: int.

**Uitvoer**
  - **rows**: `lijst[dict]` — minimaal `"rawName"`: string, `"sharedPubs"`: int.



### D9 — fitRankedLinesToBudget

**Doel**
  Knipt een genummerde ranked lijst aan zodat die binnen D1 past zonder halve
  regels of halve namen (regel is atomaire eenheid).

**Invoer**
  - **lines**: `lijst[string]` — elke string is één complete regel, reeds genummerd,
    bv. `"1. **Universiteit X** — 12 shared publications"`.
  - **budget_tokens**: int — zie D1.

**Uitvoer**
  - **fitted_lines**: `lijst[string]` — prefix van `lines` die nog binnen budget past;
    hele regels worden verwijderd vanaf het einde tot het past (geen halve regel).


### D10 — wrapRankedSectionWithHeader

**Doel**
  Zet een kop boven de ranked lijst die expliciet vermeldt hoeveel entries
  compleet zijn (“complete list: n entries”). Dat ondersteunt het strikte
  ranked-list systeemprompt: het model mag niet aanvullen tot fictieve top-5.

**Invoer**
  - **section_label**: string — bv. `"Collaborators ranked by shared publications:"`.
  - **fitted_lines**: `lijst[string]` — zie D9-uitvoer (kan leeg zijn).

**Uitvoer**
  - **ranked_section**: string — bestaat uit:
      (1) één kopregel: `section_label` + ` (complete list: ` + N + ` entry)` of
          ` entries)` afhankelijk van N (enkelvoud/meervoud),
      (2) daarna `\n` en alle regels uit `fitted_lines` achter elkaar met `\n` ertussen.
      Hierbij is N gelijk aan `len(fitted_lines)`. Bij lege `fitted_lines`: alleen kop
      + fallbackzin volgens product (bv. “No collaborators found.”).



### E1 — buildPipelineUserPrompt

**Doel**
  Voegt entiteit-beschrijving, nul of meer datasecties, de pipeline-specifieke
  instructie, en de taalregel samen tot één user prompt string. Dit is puur
  stringbouw; geen LLM.

**Invoer**
  - **entity**: **EntityRef** — `context_text()` levert één regel, bv.
      `"The following user query is related to a person named 'Jan Jansen'."`
  - **pipeline_instruction**: string — vaste pipeline-prompt + eventuele E2/E3 toevoegingen.
  - **language**: string — `"en"` | `"nl"` (koppelt aan taalblok in prompt).
  - **sections**: variadic **string**’s — nul of meer datablokken (`graph_text`,
    `documents_block`, `ranked_section`, annotaties, …). Lege strings worden weggefilterd.

**Uitvoer**
  - **user_prompt**: string — `\n\n`-concatenatie van:
      `[entity.context_text(), ...sections..., pipeline_instruction, language_block]`
    Klaar als **enige** `content` van de user-message naar het chat-endpoint (fase 1).

**Gebruik in pipelines**
  - Letterlijk elke pipeline vóór de LLM-aanroep.


### E2 — appendTopicClauseToInstruction

**Doel**
  Voegt een extra zin alinea toe aan de instructie op basis van hoe het
  onderwerp gebruikt moet worden:
  - “query”-modus: focus op dit onderwerp; vectorzoek gebruikt dezelfde string.
  - “hint”-modus: als er geen relatie is, moet het model dat expliciet zeggen
    i.p.v. te verzinnen (belangrijk bij kleine graph-first sets waar geen filter).

**Invoer**
  - **base_instruction**: string — oorspronkelijke `PIPELINE_PROMPTS[pipeline]` tekst.
  - **topic**: string — niet-lege gebruikersinvoer (max. lengte zoals API `PipelineRequest`).
  - **mode**: `"query"` | `"hint"` — bepaalt exacte toevoegzin (focus vs. eerlijk-geen-link).

**Uitvoer**
  - **extended_instruction**: string — `base_instruction + "\n\n" + <topic-clause>`.


### E3 — annotateListPipelineInstructions

**Doel**
  Voegt metadata toe bij lijst-pipelines: exact aantal beschikbare items in
  context, en bij “thema gaf geen vectorhits maar we tonen wel fallback-publicaties”
  een harde instructie om eerlijk te zeggen dat er geen thema-match was.

**Invoer**
  - **fitted_document_count**: int — aantal documenten na D3/D4.
  - **topic**: string | null.
  - **topic_vector_empty**: bool — `true` als vector geen hit gaf maar er wél fallback-pubs zijn.

**Uitvoer**
  - **annotation_fragments**: `lijst[string]` — bv.:
      `"Publications available in context: 8 (complete list — do not add entries beyond these)."`
      en optioneel een vaste `INSTRUCTION: ...` blok voor “geen thema-match”.



### F1 — selectSystemPromptForPipelineKind

**Doel**
  Kiest tussen een vol systeemprompt (citatie- en documentregels) en een
  compact ranked-list prompt zonder document-citatieregels — minder tokens en
  minder verwarring voor simpele tops.

**Invoer**
  - **pipeline_kind**: `"synthesis"` | `"ranked_list"`.

**Uitvoer**
  - **system_prompt**: string — lange **SYSTEM_PROMPT** (met citatieregels) of korte
    **SYSTEM_PROMPT_RANKED** (alleen ranked-list regels), beide platte tekst UTF-8.

**Gebruik in pipelines**
  - Synthesis: layman, NWO-CV, recente publicaties, output matchen op onderwerp,
    top onderwerpen.
  - Ranked_list: top organisaties, top samenwerkers, top externe samenwerkingen.


### F2 — selectLlmSamplingOptions

**Doel**
  Koppelt per pipeline vooringestelde sampling (temperatuur, top_k, …) om
  feitenlijsten koel te houden en narratie iets vloeiender — zonder dat elke
  route zelf opties hoeft te kennen.

**Invoer**
  - **pipeline_name**: string — bv. `"laymanSummary"` of `"cv"` (exacte enum/slug zoals API).

**Uitvoer**
  - **llm_options**: **LLMOptions** — dict die in JSON naar Ollama onder `"options"`
    wordt gezet (temperature, top_k, num_predict, …).

**Gebruik in pipelines**
  - Elke pipeline bij de eerste LLM-fase.


### F3 — streamTwoPhaseLlmResponse

**Doel**
  Start streaming van het hoofdantwoord, daarna een korte bullet-samenvatting
  in dezelfde taal. Bronnen-/debug payloads horen bij fase één volgens huidig
  ontwerp.

**Invoer**
  - **system_prompt**: string — uit F1.
  - **user_prompt**: string — uit E1.
  - **language**: string — bepaalt o.a. tweede fase samenvattingstaal.
  - **llm_options**: **LLMOptions** — uit F2 (alleen fase 1 chat).
  - **initial_event**: dict | null — bij debug: o.a. `user_prompt`, `system_prompt`,
    `publications` (lijst dict’s voor bronnen-ui), timings, `hyde_text`, … als JSON
    in eerste SSE-frame(s).
  - **sources_event**: `lijst[dict]` | null — compact voor frontend, bv. per bron:
      `{ "n": 1, "title": "...", "doi": "...", "year": 2024 }`.
  - **request_start**: float — monotonic tijd (seconden) voor TFFT-meting.

**Uitvoer**
  - **http_stream**: `StreamingResponse` — `Content-Type: text/event-stream`,
    elke chunk: regels `data: <json>\n\n` met tokens (`{"token":"..."}`), `phase_change`,
    eventueel `debug`, `sources`; stream eindigt met `data: [DONE]\n\n`.

**Gebruik in pipelines**
  - Elke pipeline (standaard UX in het portaal).

### G1 — filterPublicationsBySubject

**Doel**
  Beperkt de publicatieset tot stukken die semantisch of regelgebaseerd bij een
  onderwerp horen. Semantisch = vectorfilter over gekoppelde docs; alternatief
  is batched LLM-classificatie (duurder, expliciete beslissing nodig).

**Invoer**
  - **publications**: `lijst[Publication]` of `lijst[dict]` met doi/titel/abstract.
  - **subject**: string — gebruikers-thema.
  - **method**: `"vector"` | `"rules"` | `"llm_batch"` — welk filterpad.

**Uitvoer**
  - **filtered_publications**: zelfde elementtype als invoer, deelsubset in originele
    of relevante volgorde.
  - **scores**: `dict[string, float]` | null — optioneel doi→similarity-score bij vector.


### G2 — filterToExternalCollaborationScope

**Doel**
  Past “extern” toe zoals product het definieert: bijvoorbeeld alleen partners
  buiten de eigen organisatie, buiten eigen departement, of buiten de eigen
  universiteit. Werkt op publicatie-auteurschap of op graaf-relaties afhankelijk
  van wat de database kan.

**Invoer**
  - **input_kind**: `"publications"` | `"edges"` — welk datatype gefilterd wordt.
  - **items**: publicaties of co-auteur/affiliatie-edges (precies schema hangt van implementatie).
  - **scope**: string — bv. `"outside_own_org"` | `"outside_own_department"` | `"non_university"`.
  - **anchor_entity**: **EntityRef** — om “eigen” org/dept te bepalen.

**Uitvoer**
  - **filtered_items**: zelfde type als invoer `items`, subset.
  - **notes**: string | null — optionele trace waarom items vielen (alleen debug/log).


### G3 — aggregatePartnersFromPublications

**Doel**
  Telt hoe vaak een andere persoon of organisatie in de gefilterde set voorkomt
  als mede-auteur of affiliatie, sorteert, en maakt leesbare regels voor D9/D10.

**Invoer**
  - **publications**: `lijst[Publication]` (meestal al door G1/G2 gefilterd).
  - **dimension**: `"person"` | `"organization"` — wat de telling aggregeert.

**Uitvoer**
  - **partner_rows**: `lijst[dict]` — minimaal `"display_name"`: string,
    `"count"`: int, `"kind"`: `"person"` | `"organization"`; gesorteerd op `count` desc.
  - **formatted_lines**: `lijst[string]` | null — optioneel al direct strings voor D9,
    bv. `"1. **Naam** — 4 shared publications"`.



### G4 — selectEvidencePackForSubjectMining

**Doel**
  Kiest of de LLM alleen titels of titels+abstracts krijgt op basis van volume
  (bijv. >100 publicaties → alleen titels om tokens te beperken; anders rijkere
  context). Dit is een productregel met drempel X.

**Invoer**
  - **publication_count**: int.
  - **threshold**: int — drempel X (bv. 100).
  - **publications_with_abstract**: `lijst` objecten met titel + abstract.

**Uitvoer**
  - **evidence_pack**: dict met:
      `"mode"`: `"titles_only"` | `"titles_and_abstracts"`.
      `"lines"`: `lijst[string]` — platte tekstregels per publicatie, klaar om in E1
        te plakken zonder Document-nummering, of om alsnog door C4/D4 te gaan.



### G5 — synthesizeStructuredAnswerFromEvidence

**Doel**
  Generieke naam voor “stuur deze evidence naar het LLM met een vaste
  instructie en krijg narratief of gestructureerd antwoord”. In de praktijk is
  dit dezelfde F3-keten met een pipeline-specifieke instructie in E1.

**Invoer**
  - **evidence_text**: string — samengevoegde evidence (uit G4 of D4).
  - **instruction**: string — pipeline-specifieke opdracht voor het model.
  - **system_prompt_kind**: zelfde als F1-invoer (`synthesis` | `ranked_list`).
  - **llm_options**: **LLMOptions**.

**Uitvoer**
  - Zelfde als **F3** — gestreamde SSE-response; géén apart synchroon JSON-object.



### G6 — classifyPublicationsIntoStrategicThemes *(toekomst — niet actief)*

**Doel**
  Wijs elke publicatie toe aan nul of meer Utrecht-thema’s en aggregeer naar
  percentages. Afhankelijk van definitieve themabeschrijvingen (externe input).

**Status**
  Niet ingebouwd in het huidige product; blijft wel als **voorbereide bouwsteen** in
  dit document staan voor een latere iteratie (thema’s, classificator en UI moeten
  dan eerst vastliggen).

**Invoer**
  - **publications**: `lijst[Publication]` + resolved abstracts indien nodig.
  - **themes**: `lijst[dict]` — per thema o.a. `"id"`, `"title"`, `"description"`: string.

**Uitvoer**
  - **distribution**: dict — keys = theme id; waarde = dict:
      `{ "count": int, "share": float }` waarbij `share` tussen 0 en 1 (of 0–100%) is;
      optioneel `"unclassified_count"`: int.
  - **summary_lines**: `lijst[string]` — mensleesbare regels voor in E1 (optioneel).

**Gebruik nu**
  Geen lopende pipeline roept G6 aan.

**Toekomstige pipeline (schets)** — *alleen ter referentie wanneer dit wél wordt gebouwd*

  1. A1 → A2.
  2. G6 — classificatie naar thema’s (blokkeerbaar tot thema’s definitief zijn).
  3. E1 met instructie “percentages, rond expliciet, geen verzonnen publicaties”.
  4. G5 / F1+F2+F3 — synthesefase; uitvoer kan tabel + korte toelichting zijn.


## Sectie 2 — Pipelines: volgorde van stappen

> **Notatie:** stappen worden in volgorde uitgevoerd; `||` betekent parallel mogelijk. Waar een stap optioneel is, staat `[optioneel]`. **B1** en **B2** zijn *samengestelde* stappen: ze voeren intern parallel **B1a||B1b** respectievelijk **B2a||B2b** uit en leveren één contextrecord voor **B3**; in ketens wordt alleen **B1** / **B2** genoemd tenzij expliciet atomaire hergebruik nodig is.


### Pipeline: Layman / toegankelijke narratieve samenvatting

1. A1   — publicatiepool ophalen (sort/limit/jaar). Met onderwerp gebruiken we
   `_TOPIC_POOL=100`; zonder onderwerp `_SUMMARY_PUB_POOL=40`.
2. A2   — normaliseren.
3. B1 of B2 — graafcontextrecord voor de entiteit (**B1** = `B1a||B1b` → `PersonGraphContext`; **B2** = `B2a||B2b` → `OrganizationGraphContext`; zie sectie 1).
4. B3   — secties renderen.
   Parallel (alleen ≤60 pubs of topic-pad): **T1 → T2** over `PUBLICATION_POOL_LIMIT` →
   pre-computed research areas-blok. Bij >60 zonder topic dezelfde T1/T2-run als evidence.
5. Bij geen onderwerp: fetch `PUBLICATION_POOL_LIMIT`; `count ≤ 60` → graph_first,
   `count > 60` → T1/T2 topic_mined (geen HyDE). Bij wél onderwerp: G1-pad (zie 6).
6. Evidence-blokken (vertakking):
   - **Geen onderwerp, graph_first:** A3 → A4 → A5 → C4 (alle pubs met abstracten in blokken).
   - **Geen onderwerp, topic_mined:** T1 → T2 → selectie supporting_doc_indices → A3/A4/A5 → C4.
   - **Wel onderwerp:** G1 vector-filter (`top_k=20`) over `TOPIC_FILTER_CANDIDATE_POOL` → A3 → A4 → A5 → C4.
     Bij nul G1-treffers vallen we terug op de kop van de pool en zetten een
     `INSTRUCTION: No publications matching the topic '<topic>' …`-blok in de
     evidence-secties zodat de LLM eerlijk afsluit.
7. D1 → D2 — budget + reservering voor graaf.
8. D3 → D4 — inpassen en nummeren.
9. E1 — volledige user prompt; met onderwerp: E2 hint-modus vóór E1 samenvoegen
   (ook in de fallback-branch, zodat de LLM het thema kent en eerlijk mag
   melden dat er geen koppeling is).
10. F1 → F2 → F3 — systeem, sampling, stream.

  **Product:** E1/E2 gebruiken eenvoudige taal en minder jargon dan een formele
  samenvatting; technisch blijft het bovenstaande pad ongewijzigd.


### Pipeline: NWO-stijl CV

Volledig dezelfde keten als **Layman** (stappen 1–10 hierboven). Het enige verschil
is de E1-instructietekst, die om Markdown-secties vraagt (research areas,
publicaties, …) — vandaar dat `NwoCvPipeline` alleen de class-attribute `name`
overschrijft en `LaymanSummaryPipeline` voor de rest hergebruikt.

Topic-veld: optioneel via de frontend. Wordt het ingevuld, dan loopt de CV door
exact hetzelfde pad als layman: A1 (`limit=100`) → G1 vector-filter op de
ingevulde subject → A3/A4/A5 → C4 → D-budget → E2 hint-clausule → E1. Op nul
G1-treffers schakelt de pipeline naar `vector_topic_fallback_graph`: kop van de
pub-pool + INSTRUCTION-blok dat de LLM verplicht eerlijk te melden dat er geen
publicaties over het onderwerp gevonden zijn.


### Pipeline: Top samenwerkende organisaties (ranked)

1. D1   — budget.
2. D5 of D6 — ranked rijen ophalen (persoon vs organisatie).
3. Regels formatteren naar vaste stringvorm (naam + metric).
4. D9 → D10 — passend maken + kop met complete count.
5. E1   — user prompt met ranked instructie.
6. F1 (ranked) → F2 → F3.


### Pipeline: Top samenwerkers / coauteurs (ranked)

1. D1
2. D7 of D8 — persoon: coauteurs; org: externe medeauteurs van leden.
3. Formatteren → D9 → D10.
4. E1 → F1 (ranked) → F2 → F3.


### Pipeline: Recente publicaties (chronologisch, zonder thema)

1. A1 → A2 — recentste set uit graaf.
2. A6     — titeldeduplicatie.
3. A3 → A4 → A5 — abstracten koppelen.
4. C4 → D1 → D3 → D4 — blokken + budget.
5. E3     — aantal-in-context vermelden.
6. E1 → F1 (synthesis) → F2 → F3.


### Pipeline: Recente publicaties op thema

1. C1 — kiest vector op thema (anders dezelfde pipeline als zonder thema).
2. C3 — vector retrieval met topic als query (geen HyDE tenzij product anders wil).
3. Evidence (vertakking):
   - **Bij hits:** C4 → D1 → D3 → D4.
   - **Bij geen hits:** A1 → A2 → A6 → A3 → A4 → A5 → C4 → D1 → D3 → D4; E3 zet “geen themamatch”-vlag voor eerlijke slotzin.
4. E2 query-modus op instructie; E1; F1 (synthesis) → F2 → F3.


### Pipeline: Output matchen op onderwerp (alle relevante output voor een thema)


1. A1 → A2 — volledige set van de entiteit.
2. G1 of C3+C4 — onderwerpfilter (vector over gekoppelde docs of andere methode).
3. D1 → D3 → D4 — evidence in prompt persen.
4. E2 query-modus; E1 met instructie “alle relevante items noemen / geen verzinsels”.
5. F1 (synthesis) → F2 → F3.


### Pipeline: Top onderzoeksonderwerpen (top 5)

1. A1 → A2 — publicatiepool (max `PUBLICATION_POOL_LIMIT`).
2. A3 → A4 → A5 — abstracten koppelen (titels-only boven `TITLES_ONLY_PROMPT_THRESHOLD`).
3. T1 — topic-extractie over de **volledige pool**, parallelle batches + JSON-cache, temp 0.
4. T2/T3 — embeddings, min. `TOPIC_MIN_PUBLICATION_COUNT`, voorbeeldtitels, top 5 + citaties.
5. D9 → D10 → E1 → F1 (ranked_list) → F2 → F3.

`state.sources` = volledige mining-pool.

### Pipeline: Layman / CV — pre-computed research areas (T-serie)

Parallel aan evidence/graph: T1/T2 over `PUBLICATION_POOL_LIMIT` → *Pre-computed research areas*-blok in de synthesis-prompt voor stabielere Main themes (layman) / Research areas (CV).




### Pipeline: Top externe samenwerkingen op een onderwerp (top 5, persoon of org aggregatie)

1. A1 → A2.
2. G1   — publicaties beperken tot onderwerp (of C3 op subset gekoppeld aan entity).
3. G2   — extern-scope (definitie: buiten eigen org / dept / uni — vastleggen in product).
4. G3   — aggregeer naar gekozen dimensie (persoon of organisatie) met tellingen.
5. Formatteren naar ranked regels → D1 → D9 → D10.
6. E2 (query of hint — afhankelijk van waar striktheid nodig is); E1.
7. F1 (ranked) → F2 → F3.


### Pipeline: Topic experts (alleen organisatie; verplicht onderwerp)

1. A1 (beperkte pool recente org-publicaties) — titels als woordenschat voor HyDE-seed.
2. C3 — HyDE op trefwoord + vector top-K binnen org-scope.
3. Neo4j — `find_org_topic_expert_edges`: vector-treffers koppelen aan leden die medeauteur zijn.
4. Aggregatie — rank op score; per lid alleen publicatietitels/DOI’s (geen affiliatielijst in de stream).
5. **Geen F3-chatmodel.** SSE: `sources` → `entity_mentions` → Markdown `token` (proza met `[n]` citaten) → optioneel `debug` → `[DONE]`. Geen apart `topic_experts`-tabel-frame; de UI toont het antwoord als elke andere pipeline (Markdown + bronnenlijst).


### Pipeline: Externe samenwerkingspartners vinden (vergelijkbaar werk, buiten departement)

1. A1 → A2 — basis-evidence.
2. G2   — scope “buiten departement” (vereist departementsgrenzen in data).
3. [C3] — optioneel semantische “vergelijkbaar werk” als aparte query-as (alleen als
    data/embedding daar geschikt voor is).
4. G3 of dedicated graph query — partners scoren.
5. D1 → D9 → D10 of direct E1 met narratief — productkeuze ranked vs prose.
6. F1 → F2 → F3.


---
*Einde document.*
