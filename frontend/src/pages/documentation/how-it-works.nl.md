# Zo werkt deze site

Research AI Assistant helpt u collega's, onderzoeksgroepen en publicatiecontext bij Universiteit Utrecht te bekijken. De informatie eronder komt uit onderzoeksadministratie die in één dataset is samengebracht.

## Aan de slag

1. Op de startpagina zoekt u met het zoekveld naar een persoon of een onderzoeksgroep.
2. Open een resultaat om naar dat profiel te gaan.
3. Op de profielpagina zijn de prompts ingedeeld in categorieën in de hoofdkolom in het midden van het scherm. Selecteer een categorie om die te openen, kies een prompt en het antwoord stroomt in diezelfde kolom binnen. Het zoekveld blijft in de kop van de pagina. Rechts staat het paneel Connecties met gestructureerde lijsten uit de administratie.

## Zoeken

Typ een naam of groepsnaam in het zoekveld. Terwijl u verder typt, verschijnen suggesties. U kunt een persoon of een organisatie openen. Op profielpagina's blijft hetzelfde zoekveld in de kop staan, zodat u van entiteit kunt wisselen zonder eerst naar de startpagina te gaan.

## Waar de onderzoeksgegevens vandaan komen

- **Pure**, het onderzoeksregistratiesysteem van Universiteit Utrecht. Daarin staan personen, groepen en publicaties zoals de universiteit ze invoert.
- **OpenAlex**, een grote openbare catalogus van wetenschappelijke publicaties. Deze site gebruikt die vooral voor samenvattingen (abstracts) en aanvullende publicatiemetadata naast Pure.
- **De harvest-pijplijn**, die gegevens uit Pure, OpenAlex en andere aangesloten bronnen ophaalt, koppelt en ontdubbelt, en het resultaat in de actuele dataset laadt die de assistent gebruikt.

## Het taalmodel

De antwoordtekst wordt opgebouwd door een LLM (een groot taalmodel): software die op tekst is getraind om helder te formuleren. Bij elke aanvraag krijgt het model alleen de fragmenten die de site zojuist voor u heeft verzameld, plus uw knopkeuze en instellingen. Het model doorzoekt niet het open internet.

Het wordt aangestuurd om binnen dat materiaal te blijven. Als de gegevens over een onderwerp niets zeggen, hoort het antwoord dat te benoemen in plaats van detail bij te vullen.

## Indeling

Op een breed scherm heeft u een hoofdkolom voor de promptcategorieën en de assistent-output, en Connecties in een paneel rechts. Het zoekveld blijft in de kop staan, zodat u naar een andere persoon of groep kunt zonder eerst naar de startpagina te gaan.

Op een telefoon of een smal venster zijn dezelfde onderdelen beschikbaar. Connecties kan als zijpaneel openen of achter een knop zitten, en de promptbalk kan ingeklapt blijven tot u die opent. Alleen de indeling verandert.

Zodra u minstens één antwoord heeft gegenereerd, staat de promptbalk meestal onder de doorrolbare output in de hoofdkolom. Op kleinere schermen verschijnt hij daar als compacte balk en kan hij dichtgeklapt starten tot u hem opent.

## Het paneel Connecties

Het rechterpaneel heet Connecties. Het is opgedeeld in secties die u kunt uitklappen en dichtklappen.

- **Samenwerkingen** op de pagina van een persoon: opgesplitst in **Interne collega's** (UU-medewerkers) en **Externe samenwerkingspartners** (co-auteurs buiten de universiteit), elk met sorteeropties.
- **Leden** op de pagina van een groep: personen die in de gegevens aan die groep hangen, met sorteeropties.
- **Publicaties**: de publicatielijst met jaarbereik en sorteervolgorde. Meerdere prompts gebruiken hetzelfde jaarbereik dat u hier instelt (zie verderop).
- **Organisaties**: opgesplitst in **UU-organisaties** en **Externe organisaties**, elk met sorteeropties.
- **Bronnen in tekst**: verschijnt nadat de assistent tekst heeft geproduceerd. Daarin staan personen en organisaties die het model in die output bij naam noemt, met links naar hun profielen als de site ze kan matchen.

De cijfers in die lijsten komen uit de opgeslagen dataset, niet uit niet-onderbouwde modeltekst.

Lange lijsten worden in stappen geladen. Waar u de knop Meer laden ziet, gebruikt u die om extra regels voor die sectie op te halen.

Bij Publicaties kunt u sorteren op jaar of op titel. Open het filterelement bij die sectie om het jaarbereik en eventuele andere filteropties in te stellen. Samenwerkingen, leden en organisaties kunt u elk op naam sorteren (A–Z of omgekeerd).

Elke publicatieregel heeft acties voor de DOI: één kopieert de DOI naar het klembord, één opent de DOI in een nieuw browsertabblad.

## Als u op een promptknop drukt

1. De site selecteert het relevante materiaal uit de dataset (medeauteurschap, titels bij dit profiel, enzovoort). Heeft iemand een zeer grote publicatielijst, dan kan de site voorrang geven aan wat het best aansluit bij uw vraag en instellingen.
2. Dat materiaal gaat, met vaste instructies, naar een AI-dienst op universitaire systemen waar het model draait. Het model mag alleen gebruiken wat met uw aanvraag is meegegeven.
3. Het antwoord stroomt vervolgens in dezelfde hoofdkolom binnen terwijl het wordt opgebouwd.

Stop breekt de generatie af als u de rest van de tekst niet meer nodig heeft.

## Promptcategorieën

Prompts zijn ingedeeld in vier categorieën. Selecteer een categorienaam om die te openen, kies een prompt en voer hem uit.

- **Profielen & Samenvattingen** — Narratief Profiel, NWO stijl CV.
- **Samenwerkingen** — Top Samenwerkende Organisaties, Top Externe Samenwerkingspartners, Externe Samenwerkingen op Onderwerp, Suggereer Externe Partners.
- **Publicaties** — Recente Publicaties, Recente Publicaties op Onderwerp, Alle Output op Onderwerp, Top 5 Onderzoeksonderwerpen.
- **Algemeen** — Vind experts op onderwerp (alleen organisaties).

Sommige prompts vereisen dat u eerst een onderwerp invult; deze zijn gemarkeerd in het categoriepaneel.

## Optioneel onderwerp

Meerdere prompts accepteren of vereisen een thema (bijvoorbeeld hartziekten, klimaat, onderwijs).

Bij **Narratief Profiel** geeft de onderwerpregel vooral richting aan toon en nadruk. De tekst mag dat thema volgen waar de publicaties dat ondersteunen, en moet duidelijk zeggen als dat niet zo is. Er mag geen suggestie van een verband ontstaan dat de gegevens niet dragen.

Bij **Recente Publicaties** beïnvloedt dezelfde regel welke publicaties extra naar voren komen voordat het model ze uitschrijft. Heeft u ook een jaarbereik gezet bij Publicaties in Connecties, dan beperkt dat de set mee.

Bij **NWO stijl CV** wordt het onderwerpveld genegeerd, zodat het CV aansluit op dezelfde brede publicatieset als het profiel.

Bij **Top Samenwerkende Organisaties** en **Top Externe Samenwerkingspartners** (en de organisatievarianten van die knoppen) heeft het onderwerpveld geen invloed op de volgorde. Die volgorde komt uit vaste tellingen; het model zet die lijst vooral om in leesbare zinnen.

De volgende prompts vereisen een onderwerp en werken niet zonder:

- **Recente Publicaties op Onderwerp** — filtert op publicaties die bij het onderwerp passen.
- **Alle Output op Onderwerp** — geeft een overzicht van alle relevante output in de catalogus van de entiteit.
- **Top 5 Onderzoeksonderwerpen** — bepaalt de voornaamste onderzoeksgebieden op basis van publicaties over het onderwerp.
- **Externe Samenwerkingen op Onderwerp** — rangschikt externe partners op het aantal gedeelde publicaties over het onderwerp.
- **Vind experts op onderwerp** — zoekt leden van een organisatie die aan het onderwerp werken (alleen organisaties).

## Jaren kiezen bij publicaties

Onder Publicaties in Connecties stelt u een jaarbereik in. Dat bereik gaat mee naar het narratief profiel, het CV en recente publicaties. De prompts die samenwerkers en organisaties rangschikken veranderen daar niet door, want die rangschikken mensen en organisaties, geen publicatiejaar.

## Wat elke knop vraagt

De tekst op een knop kan gelijk lijken voor een persoon en voor een groep, maar de lijsten erachter volgen andere regels, en dat is bewust zo. In alle gevallen komt de door u gelezen tekst uit het model, op basis van de feiten die de site bij uw keuze heeft meegegeven.

### Narratief Profiel

Een toegankelijk beeld van de onderzoekslijnen, opvallende publicaties als die in de registratie staan, institutionele context en samenwerkingspatronen, geformuleerd in begrijpelijke taal voor een algemeen publiek. Kleine verwijzingen in de tekst kunnen naar publicatietitels onderaan wijzen. Beschikbaar voor een persoon of een organisatie.

### NWO stijl CV

Een CV-opzet met onderdelen zoals onderzoekslijnen, gekozen publicaties, werkplekken en samenwerkingen. Alleen voor een persoon, niet voor een groep.

### Top Samenwerkende Organisaties / Gerelateerde Organisaties

Voor een persoon, **Top Samenwerkende Organisaties**: instellingen waarmee samen gepubliceerd is, gerangschikt op het aantal gedeelde publicaties in de dataset.

Voor een organisatie, **Gerelateerde Organisaties**: andere groepen die mensen met de uwe delen, gerangschikt op het aantal gedeelde mensen dat de dataset laat zien.

De volgorde volgt uit die tellingen. Het model mag geen extra partners verzinnen of de ranglijst wijzigen.

### Top Externe Samenwerkingspartners / Top Externe Samenwerkende Personen

Voor een persoon, **Top Externe Samenwerkingspartners**: co-auteurs op basis van het aantal gedeelde publicaties in de dataset.

Voor een organisatie, **Top Externe Samenwerkende Personen**: mensen buiten de groep die wél met uw leden publiceren, op dezelfde manier gerangschikt.

De cijfers weerspiegelen wat de dataset bevat. Het model hoort ze intact te laten.

### Recente Publicaties

Een compact overzicht van nieuwer werk: titels, jaren, auteurs en korte tekstfragmenten als er een samenvatting in de registratie staat. Met een ingevuld onderwerp komen passende publicaties sterker naar voren; zonder onderwerp vooral nieuwere stukken. Beschikbaar voor een persoon of een organisatie.

### Recente Publicaties op Onderwerp

Toont recente publicaties die aansluiten bij het onderwerp dat u invult, gesorteerd op nieuwste eerst. Gebruik dit als u een gerichte weergave wilt van recent werk op een specifiek thema. Vereist een onderwerp. Beschikbaar voor een persoon of een organisatie.

### Alle Output op Onderwerp

Geeft een overzicht van alle publicaties in de catalogus van de entiteit die relevant zijn voor het onderwerp dat u invult. Gebruik dit als u een breed beeld wilt van alles over een thema, niet alleen de recentste stukken. Vereist een onderwerp. Beschikbaar voor een persoon of een organisatie.

### Top 5 Onderzoeksonderwerpen

Bepaalt de vijf onderzoeksgebieden waarop deze entiteit het meest actief is, op basis van publicatietitels en abstracts in de dataset. Vereist een onderwerp. Beschikbaar voor een persoon of een organisatie.

### Externe Samenwerkingen op Onderwerp

Geeft een overzicht van externe samenwerkingspartners, gerangschikt op het aantal gedeelde publicaties over het onderwerp dat u invult. Vereist een onderwerp. Beschikbaar voor een persoon of een organisatie.

### Suggereer Externe Partners

Voor een persoon: stelt externe onderzoekers voor wier publicaties vergelijkbare onderwerpen behandelen. Voor een organisatie: toont externe personen die het meest met leden van de groep co-publiceren. Beschikbaar voor een persoon of een organisatie.

### Vind experts op onderwerp

Zoekt leden van de geselecteerde organisatie die het nauwst aansluiten bij het onderwerp dat u invult, op basis van hun publicaties in de dataset. Vereist een onderwerp. Alleen beschikbaar voor organisaties.

## Het antwoord met gezond verstand lezen

Het model wordt aangestuurd om binnen het opgehaalde materiaal te blijven. Als er te weinig is om mee te werken, hoort het antwoord dat te zeggen in plaats van met speculatie aan te vullen.

In een output kunnen verwijzingen naar publicatietitels voorkomen. Als het model genummerde verwijzingen gebruikt, koppelt de lijst onderaan die nummers aan de records waar ze naar verwijzen. Als een antwoord klaar is, ziet u die bronnenlijst onder de output; u kunt regels aanklikken voor meer detail.

In de gegenereerde tekst zijn gemarkeerde namen van personen of groepen meestal klikbare links, zodat u een ander profiel kunt openen zonder opnieuw te zoeken.

Elk afgerond antwoordblok heeft een verwijderknop als u die beurt wilt weglaten.

## Taal en zoeken

U kunt zoeken in het Nederlands of in het Engels. Publicatietitels en andere metadata in Connecties kunnen in elke taal voorkomen, afhankelijk van hoe ze in de bronsystemen zijn geregistreerd.

## Als details ertoe doen

Ook een zorgvuldig ingeperkt model kan een nuance missen of een klein feit verkeerd weergeven. Beschouw antwoorden daarom als steun bij het lezen, niet als vervanging voor uw eigen oordeel. Waar het ertoe doet (subsidies, commissies, berichtgeving over iemands werk, of vergelijkbaar), is het de moeite waard om belangrijke namen, cijfers en beweringen te dubbelchecken tegen de originele bronnen, zoals u dat buiten deze tool ook zou doen.
