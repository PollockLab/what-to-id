// Canadian French for the Taxonomy page, over the Map's (map_fr.js): the words only the tree shows. tree_view.js puts the
// circle and the outline in French itself, as they are redrawn on every frame and measured before they are drawn.
(function(F){
var R=F.R,pl=F.pl;
Object.assign(F.words,F.RANK,{
"What the records are, counted on iNaturalist's tree at the taxon iNaturalist shows for them: the community ID when there is one, else the observer's ID.":
  "Ce que sont les observations, comptées dans l'arbre d'iNaturalist au taxon qu'iNaturalist leur donne : l'identification de la communauté s'il y en a une, sinon celle de l'observateur.",
"Find a taxon, e.g. Carex":"Trouver un taxon, p. ex. Carex","Up":"Monter","Collapse all":"Tout replier","Home view":"Vue de départ","Radial view":"Vue circulaire","About this tree":"À propos de cet arbre",
"Focus":"Taxon au centre","Outline":"Plan","Selected taxon":"Taxon choisi","Loading the taxa…":"Chargement des taxons…","Some records did not load":"Des observations n'ont pas pu être chargées","Life":"Vivant",
"Radial tree of the taxa that need an ID; the outline holds the same tree":"Arbre circulaire des taxons à identifier; le plan contient le même arbre",
// the card
"Records not identified past Life, or with no taxon.":"Observations sans identification plus précise que Vivant, ou sans taxon.",
"Show on map":"Voir sur la carte","Show in photo space":"Voir dans l'espace photo","Often confused with …":"Souvent confondu avec…","Focus here":"Mettre au centre","Open":"Ouvrir","Open more below":"Ouvrir plus bas",
"Biggest taxa below":"Principaux taxons en dessous","Taxa above":"Taxons au-dessus","Show all taxa above":"Afficher tous les taxons au-dessus","Need an ID":"À identifier","Share of all needing ID":"Part de tout ce qui est à identifier",
"Identified only to this rank":"Identifiées seulement à ce rang","No taxon":"Sans taxon","Species below":"Espèces en dessous","Part of":"Fait partie de","Groups, as on the map":"Groupes, comme sur la carte","Biggest below":"Principaux en dessous",
"Counting identifiers in __REGION__…":"Décompte des identificateurs __IN_FR__…","no identifiers in __REGION__ yet":"aucun identificateur __IN_FR__ pour l'instant","Identifier count unavailable.":"Nombre d'identificateurs non disponible.",
"The records here that need an ID, divided by the number of people who have ever identified this taxon in __REGION__.":"Les observations à identifier ici, divisées par le nombre de personnes qui ont déjà identifié ce taxon __IN_FR__.",
"This taxon's share of all the records that need an ID.":"La part de ce taxon parmi toutes les observations à identifier.",
"A record on iNaturalist that still needs an ID. It stops needing one once it becomes Research Grade or casual.":"Une observation d'iNaturalist encore à identifier. Elle ne l'est plus une fois de Qualité recherche ou occasionnelle.",
"Records whose ID stops at this taxon and goes no further down.":"Observations dont l'identification s'arrête à ce taxon et ne va pas plus bas.",
// the status line
"Opened as much as fits. Focus on a smaller taxon to open more.":"Ouvert autant que l'espace le permet. Mettez un taxon plus petit au centre pour en ouvrir plus.",
"No record of this taxon needs an ID.":"Aucune observation de ce taxon n'est à identifier.",
"this site was built without the taxon tree":"ce site a été créé sans l'arbre des taxons"});
F.rules.unshift(
R('(?:\\D+ (\\S+)\\. )?Every observation in __REGION__ that still needs an ID, counted at the taxon iNaturalist shows for it \\(.+',function(m,d){
  return (d?'Données en date du '+d+'. ':'')+"Toutes les observations __IN_FR__ encore à identifier, comptées au taxon qu'iNaturalist leur donne (l'identification de la communauté s'il y en a une, sinon celle de l'observateur) et cumulées en remontant la taxonomie d'iNaturalist. "+
  "Les anneaux sont des rangs taxonomiques, pas du temps : ce n'est pas une phylogénie datée. Un point plein veut dire que toutes les observations s'arrêtent à ce taxon; un point en partie plein, la part qui s'y arrête. "+
  "Les branches se partagent le cercle selon la racine carrée de leurs observations, pour que les petits clades restent visibles : un angle n'est pas une part. Les pourcentages du plan, et les barres sous eux, sont la part simple de chaque taxon parmi toutes les observations à identifier. "+
  "Les barres au bout des branches montrent les observations sous chacune, sur une échelle logarithmique. Cliquez pour choisir un taxon (l'arbre ne bouge pas et sa branche ressort), double-cliquez ou utilisez Ouvrir dans la fiche pour l'ouvrir ou le fermer, "+
  "Maj+clic ou Ouvrir plus bas pour ouvrir plus loin, Mettre au centre pour en faire le centre, Échap pour effacer.";}),
R('\\+# more',function(m,n){return '+'+n+' '+pl(n,'autre','autres');}),
R('\\+# more taxa',function(m,n){return '+'+n+' '+pl(n,'autre taxon','autres taxons');}),
R(': # records? need ID(?:, # only to here)?',function(m,n,o){return ' : '+n+' '+pl(n,'observation','observations')+' à identifier'+(o?', dont '+o+" pas plus loin qu'ici":'');}),
R('# records?, (.+) of all needing ID',function(m,n,p){return n+' '+pl(n,'observation','observations')+', '+p+' de tout ce qui est à identifier';}),
R('# identifiers? in __REGION__ · # needs-ID per identifier',function(m,n,k){return n+' '+pl(n,'identificateur','identificateurs')+' __IN_FR__ · '+k+' à identifier par identificateur';}),
R('In __REGION__, #% of (.+) records reach species',"Parmi les observations de $2 __IN_FR__, $1 % atteignent l'espèce"),
R('# of # records with photos, wild and verifiable, added before (\\S+), are Research Grade at species or below',
  "$1 des $2 observations avec photos, sauvages et vérifiables, ajoutées avant le $3, sont de Qualité recherche à l'espèce ou plus bas"),
R('The circle shows all # tax(?:on|a) below\\.',function(m,n){return pl(n,'Le cercle montre le seul taxon en dessous.','Le cercle montre les '+n+' taxons en dessous.');}),
R('Its # tax(?:on|a) below are not on the circle yet: .+',function(m,n){return pl(n,"Son seul taxon en dessous n'est pas encore","Ses "+n+" taxons en dessous ne sont pas encore")+' sur le cercle : Ouvrir montre le rang suivant, Ouvrir plus bas autant que possible.';}),
R('The circle shows # of the # taxa below\\. .+',"Le cercle montre $1 des $2 taxons en dessous. Ouvrir plus bas descend jusqu'à la famille (l'ordre pour les insectes) autant que l'espace le permet; ouvrez un taxon ou mettez-le au centre pour aller plus loin."),
R('The tree could not load: (.+)',function(m,e){return "Impossible de charger l'arbre : "+I18N.tr(e);}),
R('check your connection, or reload the page in a few minutes\\.','vérifiez votre connexion ou rechargez la page dans quelques minutes.'));
})(I18N_FR);
