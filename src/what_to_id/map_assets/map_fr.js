// Canadian French for the Map page, over Identify's (identify_fr.js): the words only the map shows.
// PRE rules go before Identify's, as they are narrower; POST after, as they would hide Identify's ("Open (.+)").
// The last rule takes a note made of several sentences one sentence at a time.
(function(F){
var W=F.words,R=F.R,D=F.D,pl=F.pl,C=F.C;
function T(s){return I18N.tr(s);}
var LESS=", moins celles identifiées depuis ou que vous avez déjà examinées",
  X="((?:(?!\\. [A-Z]).)+)",  // a name inside a sentence that others may follow: it stops at the sentence's end
  SUB="Où sont les observations. Tracez une zone ou choisissez un parc pour filtrer toutes les vues. Chaque point est une observation qui était à identifier et avait une photo",
  RISK="Identifier ouvre les observations dans cet ordre : les espèces inscrites à la LEP ou évaluées en péril par le COSEPAC; puis les espèces que NatureServe classe ",
  ROUND="; puis le reste dans l'ordre de la carte. Au plus 5 observations d'une espèce par tour et, dans un tour, d'abord les espèces ayant le moins d'observations de Qualité recherche ",
  WARN="Une seule approbation fait passer chacune de celles-ci en Qualité recherche : n'approuvez qu'une identification que vous feriez vous-même d'après les photos.",
  ZOOM=" Cliquez ou faites glisser sur les années pour zoomer. En bas : la période dans la vue",PICK=" Faites glisser pour choisir une période, cliquez sur une barre pour y zoomer, double-cliquez pour toutes les dates.",
  LIFE="Grands groupes du vivant, comme les oiseaux, les plantes et les champignons. Chacun a sa couleur sur la carte et dans l'espace des photos. La barre montre la part de chaque groupe parmi les observations dans la vue, ou partout __IN_FR__ lorsque « ",
  LIFE2=" » est activé. Cliquez sur un groupe pour le choisir, de nouveau pour l'effacer; les groupes se combinent entre eux et avec les taxons.";
var RANK={species:'espèce',genus:'genre',family:'famille',order:'ordre','class':'classe',phylum:'embranchement',kingdom:'règne',subspecies:'sous-espèce',variety:'variété',form:'forme',hybrid:'hybride',
  complex:'complexe',subgenus:'sous-genre',tribe:'tribu',subfamily:'sous-famille',superfamily:'superfamille',suborder:'sous-ordre',subclass:'sous-classe',subphylum:'sous-embranchement',
  subkingdom:'sous-règne',superclass:'superclasse',infraclass:'infraclasse',subterclass:'sous-infraclasse',superorder:'superordre',infraorder:'infraordre',parvorder:'parvordre',
  zoosection:'section',zoosubsection:'sous-section',subsection:'sous-section',epifamily:'épifamille',supertribe:'supertribu',subtribe:'sous-tribu',
  genushybrid:'genre hybride',infrahybrid:'infrahybride'};
F.RANK=RANK;  // tree_fr.js shows the ranks as words of their own
// the kinds of park and protected area in the national list, which adds the province: "Provincial Park, ON"
var KIND={"Provincial Park":"Parc provincial","Conservation Area":"Aire de conservation","Conservation Reserve":"Réserve de conservation","Protected Natural Area":"Zone naturelle protégée","Municipal Heritage/Natural Area":"Zone patrimoniale ou naturelle municipale",
"Municipal heritage/Natural area":"Zone patrimoniale ou naturelle municipale","Ecological Reserve":"Réserve écologique","Nature Reserve":"Réserve naturelle","Wilderness Area":"Aire de nature sauvage","Natural Area":"Zone naturelle",
"Provincially Owned Natural Area":"Zone naturelle provinciale","Migratory Bird Sanctuary":"Refuge d'oiseaux migrateurs","National Wildlife Area":"Réserve nationale de faune","Wildlife Management Area":"Aire de gestion de la faune","National Park":"Parc national",
"Representative Area Ecological Reserve":"Réserve écologique représentative","Wildland Provincial Park":"Parc provincial sauvage","City Park; Ecologically Signficant Natural Land":"Parc municipal; terrain naturel d'importance écologique","Quebec's national park":"Parc national du Québec","Protected Area":"Aire protégée",
"Provincial Wildlife Management Area":"Aire provinciale de gestion de la faune","Provincial wildlife management area":"Aire provinciale de gestion de la faune","Biodiversity reserve":"Réserve de biodiversité","Marine Protected Area":"Aire marine protégée","Natural Environment Park":"Parc naturel",
"Recreation Park":"Parc de loisirs","Provincial Recreation Area":"Aire de loisirs provinciale","Historic Park":"Parc historique","Territorial Park":"Parc territorial","Urban Park Authority":"Parc urbain",
"Quebec's national park reserve":"Réserve de parc national du Québec","Wilderness Park":"Parc de nature sauvage","Protected Area - Far North":"Aire protégée, Grand Nord","Wildlife Sanctuary":"Refuge faunique","Crown Plan Protected Area":"Aire protégée par un plan de la Couronne",
"Wilderness Reserve":"Réserve de nature sauvage","Provincial Plan Protected Area":"Aire protégée par un plan provincial","Municipal Park":"Parc municipal","Nature Reserve, Wilderness Area":"Réserve naturelle, aire de nature sauvage","Indigenous and Territorial Protected Area":"Aire protégée autochtone et territoriale",
"Park Reserve":"Réserve de parc","Traditional Conservation Area":"Aire de conservation traditionnelle","Wildlife Reserve":"Réserve faunique","Indigenous owned protected area":"Aire protégée de propriété autochtone","Marine reserve":"Réserve marine",
"National Marine Park":"Parc marin national","Conservation Park":"Parc de conservation","Special Protection Natural Environment Park":"Parc naturel à protection spéciale","National Marine Conservation Area":"Aire marine nationale de conservation","Ecological Reserve / Traditional Use Planning Area":"Réserve écologique / aire d'usage traditionnel",
"Ecological Reserve / Provincial Park":"Réserve écologique / parc provincial","National Urban Park":"Parc urbain national","Marine Park":"Parc marin","Wildlife Park":"Parc faunique","Marine Protected Area By Ministerial Order":"Aire marine protégée par arrêté ministériel"};
function cap(s){return s.charAt(0).toUpperCase()+s.slice(1);}
function parks(s){return s==='1 park'?'1 parc':s.replace(' parks',' parcs');}
function when(d){return d==='unknown'?'date inconnue':d==='before 1900'?'avant 1900':d;}
// several names in one line: each its own entry, "A and B" as "A et B" when the pair has no entry of its own
function each(s,sep,to){return s.split(sep).map(T).join(to||sep);}
function pair(s){var t=T(s);return t!==s?t:each(s,' and ',' et ');}
function flag(s){var m=/^(Only|Hide) (records )?(\S+?)('s genera| identified| observed)$/.exec(s);
  return !m?W[s]||s:m[1]==='Hide'?'Masquer les observations identifiées par '+m[3]:m[2]?'Seulement les observations de '+m[3]:'Seulement les genres de '+m[3];}
// the reasons Identify opens other records than the map counts: "a; b", the first with a capital
function why(s){return s.split('; ').map(function(c){var t=T(c);return t!==c?t:T(c.charAt(0).toLowerCase()+c.slice(1));}).join('; ');}
// a lead word is French only before a known label or a marked name (data-raw, \u0001 here): a title that starts with it stays as written
function lead(fr){return function(m,x){var t=T(x);return t!==x||x.indexOf('\u0001')>=0?fr+t:m;};}
function proj(s){return s.replace(/(^|, )(not in|in) /g,function(m,a,b){return a+(b==='in'?'dans ':'hors de ');});}
Object.assign(W,{
"Taxonomy":"Taxonomie","Every __REGION__ record that still needs an ID, counted at the taxon iNaturalist shows for it and rolled up iNaturalist's taxonomy.":"Toutes les observations __OF_FR__ encore à identifier, comptées au taxon qu'iNaturalist affiche et regroupées selon la taxonomie d'iNaturalist.",
// the page and its count

"Where the records are. Draw an area or pick a park to filter every view. Each dot is one record that needed an ID and had a photo on":SUB+", en date du",
"Where the records are. Draw an area or pick a park to filter every view. Each dot is one record that needed an ID and had a photo, updated":SUB+", mise à jour",
"Where the records are. Draw an area or pick a park to filter every view. Each dot is one record that needed an ID and had a photo.":SUB+".",
"Last updated":"Mise à jour","today":"aujourd'hui","yesterday":"hier","; some records may have an ID by now.":"; certaines observations ont pu être identifiées depuis.",
"Hover a dot for its name, click it for the photo.":"Survolez un point pour son nom, cliquez pour la photo.","Tap a dot for its photo.":"Touchez un point pour sa photo.",
"Loading":"Chargement","Count":"Décompte","In view":"Dans la vue","No records in view":"Aucune observation dans la vue","Area unresolved":"Zone non résolue","Loading older records…":"Chargement des observations plus anciennes…",
"Left Needs ID":"Ne sont plus à identifier","Records that left Needs ID":"Observations qui ne sont plus à identifier","Hide them":"Les masquer","Off":"Désactivé",
"Not counted under the project, user, photo search or lasso filters.":"Non comptées avec les filtres de projet, d'utilisateur, de recherche par photo ou de lasso.",
// the Identify link and its note
"Identify these":"Identifier celles-ci","Opens these records in the iNaturalist Identify page.":"Ouvre ces observations dans la page Identifier d'iNaturalist.",
"Records the user identified are left out; ones you skipped are hidden by iNaturalist when you are signed in.":"Les observations que l'utilisateur a identifiées sont exclues; celles que vous avez passées sont masquées par iNaturalist lorsque vous êtes connecté.",
"Identify opens records in this order: species listed under SARA or assessed at risk by COSEWIC; then species NatureServe ranks N1 or N2 (nationally critically imperiled or imperiled); then N3 (nationally vulnerable); then the rest in map order. At most 5 records of a species a round, and within a round the species with the fewest Canada Research Grade records first.":RISK+"N1 ou N2 (gravement en péril ou en péril à l'échelle nationale); puis N3 (vulnérables à l'échelle nationale)"+ROUND+"au Canada.",
"Sort by At risk first":"Trier : à risque d'abord","Reset all filters":"Réinitialiser les filtres",
"Wait for the selected areas to load, or explicitly clear or replace unresolved areas.":"Attendez le chargement des zones sélectionnées, ou effacez ou remplacez explicitement les zones non résolues.",
"Identify is unavailable until every selected area is restored.":"Identifier n'est pas disponible tant que toutes les zones sélectionnées ne sont pas rétablies.",
"Identify is unavailable until every selected area is restored or explicitly removed.":"Identifier n'est pas disponible tant que toutes les zones sélectionnées ne sont pas rétablies ou explicitement retirées.",
"Wait for loading, or explicitly clear or replace unresolved areas.":"Attendez le chargement, ou effacez ou remplacez explicitement les zones non résolues.",
"One agree makes each of these Research Grade: agree only with an ID you would make yourself from the photos.":WARN,
"too many taxa for one link, so it opens every taxon":"trop de taxons pour un seul lien, il ouvre donc tous les taxons","too many taxa left out for one link, so it keeps them":"trop de taxons exclus pour un seul lien, il les garde donc",
"Identify cannot filter records one ID from Research Grade":"Identifier ne peut pas filtrer les observations à une identification de Qualité recherche","Identify cannot filter records outside their range":"Identifier ne peut pas filtrer les observations hors de leur aire",
"sorted by At risk first: listed by SARA or COSEWIC, then N1-N2, then N3, at most 5 records of a species a round":"triées avec les espèces à risque d'abord : inscrites à la LEP ou évaluées par le COSEPAC, puis N1-N2, puis N3, au plus 5 observations d'une espèce par tour",
"Identify goes by iNaturalist's project lists as they are now, so it can open a few more or fewer records than the map counts.":"Identifier suit les listes de projets d'iNaturalist telles qu'elles sont maintenant; il peut donc ouvrir un peu plus ou un peu moins d'observations que la carte n'en compte.",
"start over":"recommencer",
// the rail: selection, groups, taxa, flags, accuracy
"Hide":"Masquer","Hide What":"Masquer Quoi","Show What: groups, taxa and flags":"Afficher Quoi : groupes, taxons et indicateurs","Your selection":"Votre sélection","Clear all":"Tout effacer",
"Show modelled range":"Afficher l'aire modélisée","Habitat model (ECCC 1 km, 1980-2010 climate): low to high":"Modèle d'habitat (ECCC 1 km, climat de 1980 à 2010) : de faible à élevé","iNaturalist range map":"Carte de répartition d'iNaturalist",
"Groups":"Groupes","Taxa":"Taxons","Forget these groups":"Oublier ces groupes","Open with all groups again":"Ouvrir de nouveau avec tous les groupes","Type one more letter":"Tapez une lettre de plus","No taxon matches":"Aucun taxon ne correspond",
"Identify only":"Identifier seulement","Paste a project number, like 90486, or its iNaturalist URL.":"Collez un numéro de projet, comme 90486, ou son URL iNaturalist.","That project is already picked.":"Ce projet est déjà choisi.",
"Added for Identify only; it does not change the map.":"Ajouté pour Identifier seulement; cela ne change pas la carte.",

"Introduced to __REGION__, per iNaturalist":"Introduites __IN_FR__, selon iNaturalist",
"Species at risk, listed in Canada or ranked N1-N3 by NatureServe Canada":"Espèces en péril, inscrites au Canada ou classées N1 à N3 par NatureServe Canada",
"Species where one more agreeing ID makes the record Research Grade, so agree only with an ID you would make yourself from the photos":"Espèces pour lesquelles une identification en accord de plus fait passer l'observation en Qualité recherche; n'approuvez donc qu'une identification que vous feriez vous-même d'après les photos",
"Records more than 50 km outside the iNaturalist range map of their label, so the ID or the location deserves a second look":"Observations à plus de 50 km hors de la carte de répartition iNaturalist de leur étiquette; l'identification ou la localisation mérite donc un second regard",
"Accuracy unknown":"Précision inconnue","No accuracy reported for the location":"Aucune précision indiquée pour la localisation","Accuracy known":"Précision connue","Any accuracy":"Toute précision",
"Observer or device reported how accurate the location is. Hides obscured locations":"L'observateur ou l'appareil a indiqué la précision de la localisation. Exclut les localisations masquées",
// the user filter
"Your genera first":"Vos genres d'abord","Other records are listed last on Identify and dimmed on the map.":"Les autres observations sont placées à la fin dans Identifier et atténuées sur la carte.",
"This map has no observer file":"Cette carte n'a pas de fichier d'observateurs","This map has no observer file.":"Cette carte n'a pas de fichier d'observateurs.","observer file does not match the map":"le fichier d'observateurs ne correspond pas à la carte",
"Enter an iNaturalist login or user number.":"Saisissez un identifiant iNaturalist ou un numéro d'utilisateur.","Could not reach iNaturalist.":"Impossible de joindre iNaturalist.",
"Ticking this unticks the other: a user's own records carry their own ID.":"Cocher cette case décoche l'autre : les observations d'un utilisateur portent sa propre identification.",
"In your genera":"Dans vos genres","Outside your genera":"Hors de vos genres",
// the map, its legend and the record card
"Map of records":"Carte des observations","Dot colours":"Couleurs des points","Colour by":"Colorer par","Colour dots by":"Colorer les points par","Levels":"Niveaux","Legend trail":"Fil d'Ariane de la légende","Legend":"Légende","When and where":"Quand et où",
"Each dot takes its group’s colour. Pick one group or taxon to colour its dots by clade.":"Chaque point prend la couleur de son groupe. Choisissez un groupe ou un taxon pour colorer ses points par clade.",
"Zoom to these records":"Zoomer sur ces observations","Location hidden":"Localisation masquée","Location over 1 km uncertain":"Localisation incertaine à plus de 1 km","agreeing":"en accord","No IDs yet":"Aucune identification pour l'instant",
"unknown":"inconnue","before 1900":"avant 1900","IDs":"Identifications","Place":"Lieu","Help identify on iNaturalist":"Aider à identifier sur iNaturalist","Not given":"Non indiqué","Research Grade":"Qualité recherche",
"This record is no longer on iNaturalist, so it leaves the map":"Cette observation n'est plus sur iNaturalist; elle quitte donc la carte","Could not load the photo":"Impossible de charger la photo",
"Could not load the records. Check your connection, or reload the page in a few minutes.":"Impossible de charger les observations. Vérifiez votre connexion ou rechargez la page dans quelques minutes.",
"Since this map was built: Now":"Depuis la création de cette carte : maintenant","Unidentified":"Non identifiée","Closest matches":"Photos les plus semblables","Show card":"Afficher la fiche","Minimize card":"Réduire la fiche",
"Save":"Enregistrer","Saved":"Enregistrée","Clear saved":"Effacer les enregistrées","Identify tab":"Onglet Identifier","Best x%":"Meilleurs x %",
"Location is blocked for this site. Allow it in your browser and system settings, then reload.":"La localisation est bloquée pour ce site. Autorisez-la dans les réglages de votre navigateur et du système, puis rechargez la page.",
"Your device could not find where it is. On a laptop, turn Wi-Fi on so the system can place you, then try again.":"Votre appareil n'a pas pu déterminer sa position. Sur un portable, activez le Wi-Fi pour que le système puisse vous situer, puis réessayez.",
// the area and the parks
"Draw":"Tracer","Upload area":"Téléverser une zone","Finish":"Terminer","Clear area":"Effacer la zone","Clear invalid area":"Effacer la zone invalide","Clear unresolved areas":"Effacer les zones non résolues","Find parks":"Trouver des parcs",
"Parks and protected areas":"Parcs et aires protégées","BC parks and protected areas":"Parcs et aires protégées de la C.-B.","Show the parks":"Afficher les parcs","Parks":"Parcs","BC parks":"Parcs de la C.-B.","Selected":"Sélectionnés","All parks":"Tous les parcs",
"iNaturalist user":"compte iNaturalist","iNaturalist project":"projet iNaturalist",
"Park":"Parc","Ecological reserve":"Réserve écologique","Protected area":"Aire protégée","Recreation area":"Aire de loisirs","Conservancy":"Aire de conservation","National park":"Parc national","drawn":"tracé","Drawn area":"Zone tracée",
"Click or tap to add corners, or drag to draw the area freehand.":"Cliquez ou touchez pour ajouter des sommets, ou faites glisser pour tracer la zone à main levée.",
"Double-click, tap the first corner or press Finish to close the area.":"Double-cliquez, touchez le premier sommet ou appuyez sur Terminer pour fermer la zone.","Esc cancels.":"Échap annule.",
"iNaturalist has no place for this park; the map uses its BC Parks boundary":"iNaturalist n'a pas de lieu pour ce parc; la carte utilise sa limite de BC Parks",
"No iNaturalist place is matched to this park; the map uses its boundary from the park list":"Aucun lieu iNaturalist n'est associé à ce parc; la carte utilise sa limite de la liste des parcs",
"The area has no ring with three distinct corners.":"La zone n'a aucun contour à trois sommets distincts.","it is not JSON.":"ce n'est pas du JSON.","This file holds no Polygon or MultiPolygon.":"Ce fichier ne contient aucun Polygon ni MultiPolygon.",
"Save it again as GeoJSON in WGS 84 (EPSG:4326), e.g. in QGIS with Export, Save Features As.":"Enregistrez-le de nouveau en GeoJSON en WGS 84 (EPSG:4326), p. ex. dans QGIS avec Exporter, Sauvegarder les entités sous.",
"Save it again as GeoJSON in WGS 84 (EPSG:4326).":"Enregistrez-le de nouveau en GeoJSON en WGS 84 (EPSG:4326).",
"No park matches.":"Aucun parc ne correspond.","Loading the list of parks.":"Chargement de la liste des parcs.","Could not load the list of parks.":"Impossible de charger la liste des parcs.","No parks selected.":"Aucun parc sélectionné.",
"A park ID must be a positive safe integer.":"Un numéro de parc doit être un entier positif.","The area in this link could not be read.":"La zone de ce lien n'a pas pu être lue.","Clear or replace it before opening Identify.":"Effacez-la ou remplacez-la avant d'ouvrir Identifier.",
"The map uses public coordinates; obscuration and location uncertainty can make the sets differ.":"La carte utilise les coordonnées publiques; le masquage et l'incertitude de localisation peuvent faire différer les deux ensembles.",
"No records inside this area match these filters.":"Aucune observation dans cette zone ne correspond à ces filtres.","Add filters to reach the rest.":"Ajoutez des filtres pour atteindre le reste.","Make the area smaller or add filters.":"Réduisez la zone ou ajoutez des filtres.",
// the dates
"Top: every year, bar height on a log scale so sparse early years show. Click or drag across years to zoom in. Bottom: the period in view. Drag to pick a period, click a bar to zoom into it, double-click for all dates. Bars count records that still need an ID, so older periods look emptier: many of their records have been identified since.":"En haut : toutes les années, hauteur des barres sur une échelle logarithmique pour montrer les premières années clairsemées."+ZOOM+"."+PICK+" Les barres comptent les observations encore à identifier, donc les périodes anciennes semblent plus vides : beaucoup de leurs observations ont été identifiées depuis.",
"Top: records still needing an ID per year, on a log scale; the line is the share of all __REGION__ records with photos that still need one. Click or drag across years to zoom in. Bottom: the period in view, faint bars all records, solid bars those still needing an ID. Drag to pick a period, click a bar to zoom into it, double-click for all dates.":"En haut : observations encore à identifier par année, sur une échelle logarithmique; la ligne est la part de toutes les observations avec photos __OF_FR__ qui le sont encore."+ZOOM+", barres pâles pour toutes les observations, barres pleines pour celles encore à identifier."+PICK,
// the glossary's lines this page opens
"Counts the records in the map view.":"Compte les observations dans la vue de la carte.","Counts every record in __REGION__, wherever the map is.":"Compte toutes les observations __IN_FR__, où que soit la carte.",
"Pick several to combine. A taxon keeps everything below it, so Bryophyta keeps all mosses.":"Choisissez-en plusieurs pour les combiner. Un taxon garde tout ce qui est sous lui : Bryophyta garde donc toutes les mousses.",
"What the map keeps. Click a chip to flip it, between keep and leave out.":"Ce que la carte garde. Cliquez sur une pastille pour l'inverser, entre garder et exclure.",
"How accurate the observer or device reported the location to be. Picking a distance also hides records whose location is hidden.":"La précision de la localisation indiquée par l'observateur ou l'appareil. Choisir une distance exclut aussi les observations dont la localisation est masquée.",
"The date the photo was taken.":"La date de prise de la photo.","The date the record was added to iNaturalist.":"La date d'ajout de l'observation à iNaturalist.",
"The map shows only the groups you saved. Show all brings back every group.":"La carte montre seulement les groupes que vous avez mémorisés. Tout voir ramène tous les groupes.",
"A quality grade on iNaturalist: a Research Grade record no longer needs an ID.":"Un niveau de qualité sur iNaturalist : une observation de Qualité recherche n'a plus besoin d'identification.",
"How many of the IDs agree with the record's community ID.":"Le nombre d'identifications en accord avec l'identification de la communauté de l'observation.",
"Records that stopped needing an ID in the last 7 or 30 days, for example by becoming Research Grade.":"Observations qui ne sont plus à identifier depuis 7 ou 30 jours, par exemple parce qu'elles sont passées en Qualité recherche.",
"The photos that look most like this one to the model, found in the full image space. 1 is the most alike.":"Les photos qui ressemblent le plus à celle-ci selon le modèle, trouvées dans tout l'espace des images. 1 est la plus semblable.",
"Its place among the closest matches, where 1 is the most alike. The numbers match the map markers.":"Son rang parmi les photos les plus semblables, où 1 est la plus semblable. Les numéros correspondent aux marqueurs de la carte.",
"Colours each dot by its Identify level. Dots without a level stay faint grey.":"Colore chaque point selon son niveau dans Identifier. Les points sans niveau restent gris pâle.",
"Colours each dot by its life group. With one group or taxon picked, the groups below it get their own colours.":"Colore chaque point selon son groupe du vivant. Lorsqu'un groupe ou un taxon est choisi, les groupes sous lui prennent leurs propres couleurs.",
"The exact place is hidden (obscured), so the map draws the record at a rounded spot.":"Le lieu exact est masqué; la carte place donc l'observation à un point arrondi.",
"The observer or device reported that the location could be more than 1 km off.":"L'observateur ou l'appareil a indiqué que la localisation pouvait être décalée de plus de 1 km."
});
var FLAG="(?:Only|Hide) (?:records )?\\S+(?:'s genera| identified| observed)",PRE=[R('Big groups of life, .+ in all of __REGION__ with All of __REGION__ on\\. Click a group .+',function(){return LIFE+T('All of __REGION__')+LIFE2;}),
R('Records that need an ID in .+','Observations à identifier __IN_FR__'),
R('(\\d{1,2} [A-Z][a-z]+ \\d{4})',function(m,d){return D(d);}),R('# days ago','il y a $1 jours'),R('# days','$1 jours'),
R('# records available to browse','$1 observations à parcourir'),R('# in view of # records','$1 dans la vue sur $2 observations'),R('# of # records','$1 sur $2 observations'),
R('# of # __REGION__ records with photos (matching these filters )?still need an ID \\((.+?)\\)\\. All-record counts from (.+)\\.',function(m,a,b,f,p,d){
  return a+' des '+b+' observations avec photos __OF_FR__'+(f?' correspondant à ces filtres':'')+' sont encore à identifier ('+p+'). Décompte de toutes les observations en date du '+D(d)+'.';}),
R('Show the records that left Needs ID in the last # days','Afficher les observations qui ne sont plus à identifier depuis $1 jours'),
R('#( in view)? left Needs ID (?:in the last # days|since (.+?))(?:, # as Research Grade)?',function(m,n,v,w,d,g){
  return n+(v?' dans la vue':'')+' '+pl(n,"n'est plus","ne sont plus")+' à identifier depuis '+(w?w+' jours':'le '+D(d))+(g?', dont '+g+' en Qualité recherche':'');}),
R('(\\d+ [A-Z][a-z]+(?: \\d{4})?) to (\\d+ [A-Z][a-z]+(?: \\d{4})?), UTC',function(m,a,b){return 'Du '+D(a)+' au '+D(b)+', UTC';}),
R('Before (.+) only Research Grade is counted\\.',function(m,d){return 'Avant le '+D(d)+', seule la Qualité recherche est comptée.';}),
R('Could not load the records that left Needs ID \\((.+)\\)\\.','Impossible de charger les observations qui ne sont plus à identifier ($1).'),
// the Identify note
R('Identify cannot add the (.+) group to picked taxa, so it opens every taxon',function(m,g){return 'Identifier ne peut pas ajouter le groupe '+pair(g)+' aux taxons choisis, il ouvre donc tous les taxons';}),
R('Identify cannot leave out the (.+) group beside picked taxa, so it keeps it',function(m,g){return 'Identifier ne peut pas exclure le groupe '+pair(g)+' en plus des taxons choisis, il le garde donc';}),
R('it also opens records (.+) \\(Identify only\\), which the map cannot count(?:, so up to # rather than the # on the map)?',function(m,p,a,b){
  return 'il ouvre aussi les observations '+proj(p)+' (Identifier seulement), que la carte ne peut pas compter'+(a?", donc jusqu'à "+a+' plutôt que les '+b+' de la carte':'');}),
R('(One agree makes each of these Research Grade: agree only with an ID you would make yourself from the photos\\. )?(.+), so it opens (?:the first # of these # records|these records) by id in batches of up to #, less any identified since or already reviewed by you\\.',function(m,w,y,a,b,n){
  return (w?WARN+' ':'')+cap(why(y))+'; le lien ouvre donc '+(a?'les '+a+' premières de ces '+b+' observations':'ces observations')+" par numéro, en lots d'au plus "+n+LESS+'.';}),
R('Identify shows more records than the map: '+X+'\\.',function(m,y){return 'Identifier montre plus d\'observations que la carte : '+why(y)+'.';}),
R('The map count does not include the Identify only project filter \\((.+)\\), so Identify opens (?:at most the # records shown|fewer records than the map shows)\\.',function(m,p,n){
  return "Le décompte de la carte n'inclut pas le filtre de projet Identifier seulement ("+proj(p)+'); Identifier ouvre donc '+(n?'au plus les '+n+' observations affichées':"moins d'observations que la carte n'en montre")+'.';}),
R('Open only the first #','Ouvrir seulement les $1 premières'),R('Open all # in # batches','Ouvrir les $1 en $2 lots'),R('All # batches opened','Les $1 lots sont ouverts'),R('Open in Identify · batch # of #','Ouvrir dans Identifier · lot $1 sur $2'),
// the user filter
R('User: (\\S+) · (.+)',function(m,u,x){return 'Utilisateur : '+u+' · '+T(x);}),R('('+FLAG+')((?:, '+FLAG+')*)',function(m){return m.split(', ').map(flag).join(', ');}),
R('(\\S+) has fewer than # IDs in any __REGION__ genus yet\\.',function(m,u,n){return u+' a moins de '+n+" identifications dans chaque genre __IN_FR__ pour l'instant.";}),
R('Try (.+?)(?: or (.+))?\\.',function(m,a,b){return 'Essayez « '+flag(a)+' »'+(b?' ou « '+flag(b)+' »':'')+'.';}),
R('Your top (?:genus|# genera), ([\\d.]+)% of your # IDs in __REGION__\\.',function(m,n,p,t){return (n?'Vos '+n+' principaux genres':'Votre principal genre')+', '+C(p)+' % de vos '+t+' identifications __IN_FR__.';}),
R('Genera where (\\S+) has at least # IDs in __REGION__ \\(# gen(?:us|era)\\)(?:; none reach # yet)?\\.',function(m,u,n,k,x){
  return 'Genres où '+u+' a au moins '+n+' identifications __IN_FR__ ('+k+' '+pl(k,'genre','genres')+')'+(x?"; aucun n'atteint encore "+x:'')+'.';}),
R('Only the first # taxa were read\\.','Seuls les $1 premiers taxons ont été lus.'),
R('Identify gets only the top (?:genus|# genera) by records to identify\\.',function(m,n){return 'Identifier ne reçoit que '+(n?'les '+n+' principaux genres':'le principal genre')+' selon les observations à identifier.';}),
R('The map hides records (\\S+) identified(?: \\(first # only\\))?, so its count is approximate\\.',function(m,u,n){return 'La carte masque les observations identifiées par '+u+(n?' (les '+n+' premières seulement)':'')+'; son décompte est donc approximatif.';}),
R("Reading (\\S+)'s IDs in __REGION__(?:, page # of up to #)?…",function(m,u,p,n){return 'Lecture des identifications de '+u+' __IN_FR__'+(p?', page '+p+' sur au plus '+n:'')+'…';}),
R('Finding records (\\S+) identified in this view(?:, page #)?…',function(m,u,p){return 'Recherche des observations identifiées par '+u+' dans cette vue'+(p?', page '+p:'')+'…';}),
R('Looking up (.+) on iNaturalist…','Recherche de $1 sur iNaturalist…'),R('No iNaturalist user "(.+)"','Aucun utilisateur iNaturalist « $1 »'),
R('Showing records observed by (\\S+)\\.','Affichage des observations de $1.'),R('Hiding records (\\S+) identified\\.','Masquage des observations identifiées par $1.'),
// chips, projects, taxa
R('(.+) \\(Identify only\\)',function(m,n){return T(n)+' (Identifier seulement)';}),R('(.+) is on the map, so it filters the map too\\.','$1 est sur la carte; il filtre donc aussi la carte.'),
R('Click to (pick|leave out) instead',function(m,a){return 'Cliquez pour '+(a==='pick'?'choisir':'exclure')+' plutôt';}),
R('Show the # taxa one by one, to remove or leave out any of them','Afficher les $1 taxons un par un, pour en retirer ou en exclure'),
R('Split (.+) into its # taxa',function(m,x,n){return 'Séparer '+T(x)+' en ses '+n+' taxons';}),R('Photo search: "(.*)" \\(#\\)','Recherche par photo : « $1 » ($2)'),
R('(.+)\\. Click to pick\\.',function(m,h){return T(h)+'. Cliquez pour choisir.';}),R('Within (\\d[\\d,.]* k?m)','À $1 près'),
R('Reported accuracy of (.+) or better\\. Hides obscured locations','Précision indiquée de $1 ou mieux. Exclut les localisations masquées'),
R('Show only (.+); click again to show all',function(m,l){return 'Afficher seulement '+T(l)+'; cliquez de nouveau pour tout voir';}),
R('Kept for the other views, not applied here: (.+)\\.',function(m,l){return 'Conservé pour les autres vues, non appliqué ici : '+each(l,', ')+'.';}),
// the record: tooltip, card, histogram
R('(Uploaded|Observed) (\\S+) to (\\S+)',function(m,k,a,b){return T(k)+' : '+(a==='start'?'du début':'du '+a)+(b==='now'?" à aujourd'hui":' au '+b);}),
R('\\(([a-z]+)\\)',function(m,r){return '('+(RANK[r]||r)+')';}),R('observed (.+)',function(m,d){return 'observée : '+when(d);}),R('(.+) \\(# days? later\\)',function(m,d,n){return when(d)+' ('+n+' '+pl(n,'jour','jours')+' plus tard)';}),
R('(\\d+\\+?) IDs?(?:, (\\d+\\+?)( agreeing)?)?',function(m,n,a,w){return n+' '+pl(n,'identification','identifications')+(a?', '+a+(w?' en accord':''):'');}),
R(', so it no longer needs an ID\\.(?: Now identified as (.+)\\.)?',function(m,x){return ', donc plus à identifier.'+(x?' Maintenant identifiée comme '+x+'.':'');}),
R('Since this map was built: (Now casual, so it no longer needs an ID\\.)? ?(?:Now identified as (.+)\\.)?',function(m,c,x){
  return 'Depuis la création de cette carte : '+(c?'maintenant informelle, donc plus à identifier.'+(x?' ':''):'')+(x?(c?'M':'m')+'aintenant identifiée comme '+x+'.':'');}),
R('Match #: (.+)',function(m,n,x){return 'Photo semblable '+n+' : '+T(x);}),R('Saved \\(#\\)','Enregistrées ($1)'),
R('(Week of )?((?:\\d+ )?(?:[A-Z][a-z]+ )?\\d{4}): #(?: of # still need an ID \\((.+?)\\))?',function(m,w,d,n,t,p){return (w?'Semaine du ':'')+D(d)+' : '+n+(t?' sur '+t+' à identifier ('+p+')':'');}),
// the area and the parks
R('Loading '+X+'\\.','Chargement de $1.'),R('Could not restore '+X+'\\.','Impossible de rétablir $1.'),R('Identify uses the iNaturalist park filter for '+X+'\\.',"Identifier utilise le filtre de parc d'iNaturalist pour $1."),
R('iNaturalist has no place for (.+), so the map uses (their BC Parks boundaries|its BC Parks boundary)\\.',function(m,x,b){return "iNaturalist n'a pas de lieu pour "+x+'; la carte utilise donc '+(/^their/.test(b)?'leurs limites':'sa limite')+' de BC Parks.';}),
R('No iNaturalist place is matched to (.+), so the map uses (their boundaries|its boundary) from the park list\\.',function(m,x,b){return "Aucun lieu iNaturalist n'est associé à "+x+'; la carte utilise donc '+(/^their/.test(b)?'leurs limites':'sa limite')+' de la liste des parcs.';}),
R('Or open the box around (.+) in one link, about # records',function(m,x,n){return 'Ou ouvrez le rectangle autour de '+(x==='the shape'?'la forme':x)+' en un seul lien, environ '+n+' observations';}),
R('Simplified from # to # corners\\.','Simplifiée de $1 à $2 sommets.'),R('This file is over # MB\\.','Ce fichier dépasse $1 Mo.'),R('Could not use (.+?): (.+)',function(m,f,e){return "Impossible d'utiliser "+f+' : '+T(e);}),
R('This file is in (.+?), not longitude and latitude\\.','Ce fichier est en $1, et non en longitude et latitude.'),R('This file holds a (\\w+), not a Polygon or MultiPolygon\\.','Ce fichier contient un $1, et non un Polygon ou un MultiPolygon.'),
R('Coordinates such as (.+) are not longitude and latitude; the file is likely in a projected CRS such as BC Albers \\(EPSG:3005\\)\\.','Des coordonnées comme $1 ne sont pas une longitude et une latitude; le fichier est probablement dans un SCR projeté comme BC Albers (EPSG:3005).'),
R('Keep typing to narrow: (1 park|# parks) more\\.',function(m,k){return 'Continuez à taper pour préciser : encore '+parks(k)+'.';}),
R('(1 park|# parks)( match)?\\.',function(m,k,n,x){return parks(k)+(x?n?' correspondent':' correspond':'')+'.';}),R('# selected',function(m,n){return n+' '+pl(n,'sélectionné','sélectionnés');}),
R('(.+) (removed|selected), (1 park|# parks) selected\\.',function(m,x,a,k,n){return x+(a==='removed'?' retiré, ':' sélectionné, ')+parks(k)+' '+(n?'sélectionnés':'sélectionné')+'.';}),
R('Park (\\S+) \\(invalid ID\\)','Parc $1 (numéro invalide)'),R('(BC park|Park) (\\S*\\d\\S*)',function(m,b,k){return 'Parc '+(b==='Park'?'':'de la C.-B. ')+k;}),
R('Unknown (BC park|park) key (.+)',function(m,b,k){return 'Clé de parc'+(b==='park'?'':' de la C.-B.')+' inconnue : '+k;}),
R('Exact: (?:# records in # batches of up to #|this record by id|these # records by id)(, less any identified since or already reviewed by you)?\\.',function(m,n,k,b,t,l){
  return 'Exact : '+(n?n+' observations en '+k+" lots d'au plus "+b:t?'ces '+t+' observations par numéro':'cette observation par numéro')+(l?LESS:'')+'.';}),
R('Exact: the first # of # records in # batches of up to #, less any identified since or already reviewed by you\\.',"Exact : les $1 premières de $2 observations en $3 lots d'au plus $4"+LESS+'.'),
R('# records: too many to open exactly \\(limit #\\)\\.','$1 observations : trop pour les ouvrir exactement (limite de $2).'),
R('Identify now opens the box around (.+), about # records\\.',function(m,x,n){return 'Identifier ouvre maintenant le rectangle autour de '+(x==='the shape'?'la forme':x)+', environ '+n+' observations.';})
],POST=[
R('# records?',function(m,n){return n+' '+pl(n,'observation','observations');}),R('Not (.+)',lead('Sauf ')),R('not (.+)',lead('sauf ')),R('in (.+)',lead('dans ')),R('project (\\d+)','projet $1'),
R('Remove (.+)',lead('Retirer ')),R('Keep (.+)',lead('Garder ')),R('Other (.+)',lead('Autres ')),
R('Close the ranks under (.+)',lead('Fermer les rangs sous ')),R('Ranks under (.+)',lead('Rangs sous ')),
R('Open (.+)',lead('Ouvrir ')),R('Close (.+)',lead('Fermer ')),
// all of its sentences or none: a title with a full stop in it ("Birds of B.C. Parks") stays as written
[/^.*[.…] [A-Z][\s\S]*$/,function(s){var p=s.replace(/([.…]) (?=[A-Z])/g,'$1\n').split('\n'),t=p.map(T);return t.some(function(x,i){return x===p[i];})?s:t.join(' ');}]
];
// Identify says "en vue"; this page says "dans la vue" throughout
F.rules.forEach(function(r){var f=r[1];if(/in view/.test(r[0].source))r[1]=function(){return f.apply(this,arguments).replace(' en vue',' dans la vue');};});
F.rules.unshift.apply(F.rules,PRE);
Object.assign(W,KIND);
F.rules.unshift(R('(Park|Ecological reserve|Protected area|Recreation area|Conservancy|National park|'+Object.keys(KIND).join('|')+'), ([A-Z]{2}(?:/[A-Z]{2})*)',function(m,k,p){return W[k]+', '+p;}));
// BC only
Object.assign(W,{"Identify opens records in this order: species listed under SARA or assessed at risk by COSEWIC; then species NatureServe ranks S1 or S2 in BC (critically imperiled or imperiled); then S3 (vulnerable); then the rest in map order. At most 5 records of a species a round, and within a round the species with the fewest BC Research Grade records first.":RISK+"S1 ou S2 en C.-B. (gravement en péril ou en péril); puis S3 (vulnérables)"+ROUND+"en C.-B.",
"sorted by At risk first: listed by SARA or COSEWIC, then BC S1-S2, then BC S3, at most 5 records of a species a round":"triées avec les espèces à risque d'abord : inscrites à la LEP ou évaluées par le COSEPAC, puis S1-S2 en C.-B., puis S3 en C.-B., au plus 5 observations d'une espèce par tour",
"Species at risk, listed in Canada or BC S1-S3":"Espèces à risque, inscrites au Canada ou classées S1-S3 en C.-B."});
F.rules.unshift(R('All of BC','Toute la C.-B.'));
// end BC only
F.rules.push.apply(F.rules,POST);
})(I18N_FR);
