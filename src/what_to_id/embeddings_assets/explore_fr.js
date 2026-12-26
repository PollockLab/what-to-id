// Canadian French for Explore's own bar, over Identify's (identify_fr.js): the search box, the counts, the
// pane switch and the state bar. The panes are pages of their own and bring their own words.
(function(F){
var W=F.words,R=F.R;
function T(s){return I18N.tr(s);}
Object.assign(W,{
"Explore: map and photo space":"Explorer : carte et espace photo","Search":"Chercher","Taxonomy":"Taxonomie","View":"Vue","Legend":"Légende","Photo space":"Espace photo",
"Your selection":"Votre sélection","Active filters":"Filtres actifs","Show cards":"Fiches","About this view":"À propos de cette vue",
"Click to show or hide beside the others. Drag or Alt+arrows to reorder":"Cliquez pour afficher ou masquer à côté des autres. Faites glisser, ou Alt+flèches, pour réordonner",
// the counts, each after a number of its own
"to identify":"à identifier","in photo space":"dans l'espace photo",", in map view":", dans la vue de la carte",
// the search box
"Search taxa and photos":"Chercher des taxons et des photos","Search taxa, places and people":"Chercher des taxons, des lieux et des personnes",
"Taxon, place or person":"Taxon, lieu ou personne","Taxon, or describe a photo":"Taxon, ou photo (en anglais)",
"A taxon name, or a photo described in words, as a hummingbird at a flower":"Un nom de taxon, ou une photo décrite en anglais, par exemple « a hummingbird at a flower »",
"Taxon":"Taxon","Place":"Lieu","Project":"Projet","Photos":"Photos","record":"observation","records":"observations",
"Photos like “\u0001”":"Photos comme « \u0001 »","Searching…":"Recherche en cours…","No matching photos.":"Aucune photo correspondante.",
"Downloading search model…":"Téléchargement du modèle de recherche…","Search model not downloaded":"Modèle de recherche non téléchargé",
"this index has no text search model yet":"cet index n'a pas encore de modèle de recherche par texte",
// the ? beside a pane's name
"Every photo placed so that photos the model finds alike sit together. Distance is not confidence.":"Toutes les photos, placées pour que celles que le modèle trouve semblables soient voisines. La distance n'indique pas la confiance.",
"Every __REGION__ record that still needs an ID, counted at the taxon iNaturalist shows for it and rolled up iNaturalist's taxonomy.":"Toutes les observations __OF_FR__ encore à identifier, comptées au taxon qu'iNaturalist affiche et regroupées selon la taxonomie d'iNaturalist."
});
[['',''],[', in view',', dans la vue'],[', both in view',', les deux dans la vue']].forEach(function(v){
  W['on map'+v[0]]='sur la carte'+v[1];W['on map'+v[0]+', in photo view']='sur la carte'+v[1]+", dans la vue de l'espace photo";});
// the note behind the i button: a site without the photo space or the photo search drops their words
[0,1].forEach(function(space){[0,1].forEach(function(photo){
  W["Click a pane to show or hide it beside the others; the last one stays. On a phone a click shows that pane alone. The panes share one selection: change a filter in any and the others follow. Dates, months, show only, groups, taxa"+
    (photo?", the photo search":"")+" and the map's area"+(space?" and the photo space's lasso":"")+" travel across; projects stay with the map. The taxonomy counts what the map shows"+
    (space?", or the photo space's points when the map is hidden":"")+", and its Show on map sends its taxon to the map."]=
  "Cliquez sur un volet pour l'afficher ou le masquer à côté des autres; le dernier reste. Sur un téléphone, un clic affiche ce volet seul. Les volets partagent une même sélection : changez un filtre dans l'un et les autres suivent. Les dates, les mois, « Afficher seulement », les groupes, les taxons"+
    (photo?", la recherche par photo":"")+(space?", la zone de la carte et le lasso de l'espace photo":" et la zone de la carte")+" passent de l'un à l'autre; les projets restent avec la carte. La taxonomie compte ce que la carte montre"+
    (space?", ou les points de l'espace photo quand la carte est masquée":"")+", et son bouton Voir sur la carte envoie son taxon à la carte.";
});});
F.rules.unshift(
R('Downloading search model… #%','Téléchargement du modèle de recherche… $1 %'),
R('Search failed: (.+)',function(m,x){return 'Échec de la recherche : '+T(x);}),
R('Text search needs a search model\\. Downloading search model, about # MB, once\\. It is stored in this browser afterwards\\. A full species name or an observation link needs no download\\.',
  "La recherche par texte demande un modèle de recherche. Il sera téléchargé une seule fois, environ $1 Mo, puis gardé dans ce navigateur. Un nom d'espèce complet ou un lien d'observation ne demande aucun téléchargement."),
R('Resize (.+) and (.+)',function(m,a,b){return 'Redimensionner '+T(a)+' et '+T(b);}),
R('Panes, left to right: (.+)',function(m,l){return 'Volets, de gauche à droite : '+l.split(', ').map(T).join(', ');}),
R('Project (.+)','Projet $1'),
R('Kept for the other views, not applied here: (.+)\\.',function(m,l){return 'Conservé pour les autres vues, non appliqué ici : '+l.split(', ').map(T).join(', ')+'.';}));
})(I18N_FR);
