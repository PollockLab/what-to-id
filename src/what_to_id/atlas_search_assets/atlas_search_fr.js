// Canadian French for the national Photo search page, over Identify's (identify_fr.js): the words only this page shows.
// The confirmed look-alikes are BC's, whose page stays in English.
(function(F){
var W=F.words,R=F.R,pl=F.pl;
function T(s){return I18N.tr(s);}
function picked(n){return n+' '+pl(n,'photo choisie','photos choisies');}
var RANK={kingdom:'règne',phylum:'embranchement',subphylum:'sous-embranchement','class':'classe',subclass:'sous-classe',order:'ordre',suborder:'sous-ordre',
  superfamily:'superfamille',family:'famille',subfamily:'sous-famille',tribe:'tribu',genus:'genre',subgenus:'sous-genre',section:'section',complex:'complexe',
  species:'espèce',subspecies:'sous-espèce',variety:'variété',form:'forme',hybrid:'hybride',
  superclass:'superclasse',infraclass:'infraclasse',subterclass:'sous-infraclasse',superorder:'superordre',infraorder:'infraordre',parvorder:'parvordre',
  zoosection:'section',zoosubsection:'sous-section',subsection:'sous-section',epifamily:'épifamille',supertribe:'supertribu',subtribe:'sous-tribu',
  genushybrid:'genre hybride',infrahybrid:'infrahybride'};
Object.assign(W,{
"Photo search":"Recherche par photo","Search":"Chercher","Example searches":"Exemples de recherche",
"Type a species name, describe a photo, or paste an iNaturalist observation link or number":"Écrivez un nom d'espèce, décrivez une photo en anglais, ou collez le lien ou le numéro d'une observation iNaturalist",
"a species name, a hummingbird at a flower, or an observation link":"un nom d'espèce, ou le lien d'une observation",
"Download and search":"Télécharger et chercher","Downloading search model":"Téléchargement du modèle de recherche",
"Filter by taxon (optional)":"Filtrer par taxon (facultatif)","Find a taxon to keep or leave out":"Chercher un taxon à garder ou à retirer","Taxon, e.g. Fungi":"Taxon, p. ex. Fungi",
"Matching taxa":"Taxons trouvés","Taxon filters":"Filtres de taxons","No taxa found.":"Aucun taxon trouvé.","Keep":"Garder","Leave out":"Retirer",
"Keeps results inside the picked taxa and drops results inside the left-out ones. It filters the matches shown, it does not search inside a taxon: for that, name the taxon in your words.":"Garde les résultats qui font partie des taxons choisis et enlève ceux des taxons retirés. Ce filtre agit sur les résultats affichés, il ne cherche pas dans un taxon : pour cela, nommez le taxon dans votre recherche.",
"Results":"Résultats","Searching...":"Recherche en cours...","Loading photo details from iNaturalist...":"Chargement des détails des photos depuis iNaturalist...",
"No matching photos.":"Aucune photo correspondante.","No photo":"Pas de photo","Unidentified":"Non identifiée","Date unknown":"Date inconnue","Show on map":"Voir sur la carte","Matches":"Correspond",
"Tick photos that match, then search again":"Cochez les photos qui correspondent, puis relancez la recherche",
"How close the photo is to the query, 0 to 1. Compare within this list only: a sentence scores lower than a photo-to-photo search.":"À quel point la photo ressemble à la recherche, de 0 à 1. Ne comparez qu'à l'intérieur de cette liste : une phrase obtient un score plus bas qu'une recherche de photo à photo.",
"This index has no text search model yet. Use \"More like this\" on a photo instead.":"Cet index n'a pas encore de modèle de recherche par mots. Utilisez plutôt « Plus de photos semblables » sous une photo."
});
F.rules.unshift(
R('Search the photos of Canadian observations that still need an ID, then open the hits in iNaturalist Identify\\. Only records observed since (\\d+) can be searched\\. .+',"Cherchez parmi les photos des observations du Canada qui attendent encore une identification, puis ouvrez les résultats dans l'outil Identifier d'iNaturalist. Seules les observations faites depuis $1 peuvent être cherchées. La similarité indique à quel point une photo ressemble à vos mots ou à votre photo, pas à quel point son identification est sûre. Les noms sont les identifications actuelles d'iNaturalist. Beaucoup de noms d'espèces fonctionnent en français ; pour décrire une photo, écrivez en anglais."),
R('Text search needs a search model\\. Downloading search model, about # MB, once, best on Wi-Fi\\. .+',"La recherche par mots a besoin d'un modèle. Il pèse environ $1 Mo et se télécharge une seule fois, de préférence en Wi-Fi. Il reste ensuite dans ce navigateur. Un nom d'espèce complet ou le lien d'une observation ne demande aucun téléchargement."),
R('Downloading search model, about # MB, once\\.\\.\\.','Téléchargement du modèle de recherche, environ $1 Mo, une seule fois...'),
R('Searching again with # picked photos?\\.\\.\\.',function(m,n){return 'Nouvelle recherche avec '+picked(n)+'...';}),
R('Search again with # picked photos?',function(m,n){return 'Relancer la recherche avec '+picked(n);}),
R('(?:Failed to fetch|Load failed|NetworkError when attempting to fetch resource\\.)','la connexion a échoué. Vérifiez votre accès à Internet, puis réessayez.'),
R('Something went wrong: (.+)',function(m,e){return 'Un problème est survenu : '+T(e);}),
R('Taxon search failed: (.+)',function(m,e){return 'La recherche de taxon a échoué : '+T(e);}),
R('iNaturalist returned (\\d+) (?:while loading the photos|for the taxon search)\\.','iNaturalist a répondu $1.'),
R('The province list returned (\\d+)\\. Reload the page\\.','La liste de la province a répondu $1. Rechargez la page.'),
R('Could not load (?:the search index|.+) \\((\\d+)\\)',"Impossible de charger l'index de recherche ($1)."),
R('Could not download the search model \\((\\d+)\\)\\.','Impossible de télécharger le modèle de recherche ($1).'),
R('Observation (\\d+) is not in the index\\. It may be new, or no longer need an ID\\.',"L'observation $1 n'est pas dans l'index. Elle est peut-être récente, ou n'attend plus d'identification."),
R('None of the best (\\d+) matches are inside your taxon filter\\. Name the taxon in your words instead\\.','Aucun des $1 meilleurs résultats ne passe votre filtre de taxons. Nommez plutôt le taxon dans votre recherche.'),
R('Left out: (.+)\\.',function(m,l){return 'Retirées : '+l.split(', ').map(T).join(', ')+'.';}),
R('(\\d+) no longer need an ID',function(m,n){return n+pl(n," n'attend plus d'identification"," n'attendent plus d'identification");}),
R('(\\d+) no longer returned by iNaturalist',function(m,n){return n+pl(n," n'est plus fournie"," ne sont plus fournies")+' par iNaturalist';}),
R('(\\d+) outside the taxon filter','$1 hors du filtre de taxons'),
R('Identify (\\d+) \\(IDs (\\d+) to (\\d+)\\)','Identifier $1 (observations $2 à $3)'),R('Open in iNaturalist Identify \\((\\d+)\\)','Ouvrir dans Identifier sur iNaturalist ($1)'),
R('More photos like observation (\\d+)',"Plus de photos semblables à l'observation $1"),R('Observation (\\d+) matches',"L'observation $1 correspond"),
R('Open observation (\\d+) on iNaturalist: (.+)',function(m,n,t){return "Ouvrir l'observation "+n+' sur iNaturalist : '+T(t);}),
R('Keep only (.+)','Garder seulement $1'),R('Leave out (.+)','Retirer $1'),R('Remove (.+) filter','Enlever le filtre $1'),R('Not (.+)','Sans $1'),
R('(.+), ('+Object.keys(RANK).join('|')+')',function(m,t,r){return t+', '+RANK[r];}),
R('Photos like observation (\\d+)(?: and # picked photos?)? \\((\\d+)\\)',function(m,id,p,n){return "Photos semblables à l'observation "+id+(p?' et à '+picked(p):'')+' ('+n+')';}),
R('Photos matching "(.+)"(?: and # picked photos?)? \\((\\d+)\\)',function(m,q,p,n){return 'Photos pour « '+q+' »'+(p?' et '+picked(p):'')+' ('+n+')';})
);
})(I18N_FR);
