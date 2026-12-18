// Smoke-test the classic scripts in their actual loading order without a browser.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert');
const noop=()=>{};
const element={style:{setProperty:noop},dataset:{},classList:{toggle:noop},setAttribute:noop,removeAttribute:noop};
const context=vm.createContext({assert,structuredClone,atob,btoa,window:{addEventListener:noop},localStorage:{},
 document:{body:element,documentElement:element,querySelector:()=>element,querySelectorAll:()=>[],addEventListener:noop},
 speechSynthesis:{getVoices:()=>[],cancel:noop,resume:noop},scrollTo:noop});
const read=file=>fs.readFileSync(require('node:path').join(__dirname,'..','frontend',file),'utf8');
const html=read('index.html');
for(const [_,file,code] of html.matchAll(/<script(?: src="\/(.*?)")?>([\s\S]*?)<\/script>/g)){
 vm.runInContext(file?read(file):code,context);
}
vm.runInContext(`
 assert.match(pages(),/Espace adulte/);
 for(const ti of ['Le cycle de l’eau','La photosynthèse pour les enfants'])
   assert(courseIcon({ti,title_svg:[]}).includes('data:image/svg'));
 for(const text of ['Minou, génère-moi une photo de chat','Je veux une image de la lune','Dessine un lion','وريني صورة دلفين','ارسم لي وردة'])assert(wantsPhoto(text),text);
 for(const text of ['Lis la description de l’image','Comment faire une photo ?','Montre-moi mes cours','Explique cette image'])assert(!wantsPhoto(text),text);
 assert.match(pages(),/Connexion par clé/);
 assert.match(pages(),/Écouter les instructions/);
 assert.equal(keyString(keyBytes('-_8')),'-_8');
 S.pg='doors';
 for(const label of ['Parent','Professeur','Administration'])assert(pages().includes(label));
 for(const page of ['parent','teacher']){S.pg=page;assert.match(pages(),/Mot de passe/)}
 directory={accounts:[],children:[],active:1};
 S.role='admin';S.pg='dash';assert.match(pages(),/Créer un compte/);
 S.pg='account';assert.match(pages(),/Enfants autorisés/);
 S.role='parent';S.pg='dash';assert.match(pages(),/Progrès de mes enfants/);assert.equal(nav(),'');
 S.role='teacher';S.pg='dash';assert.match(pages(),/Tableau de bord/);
 assert.equal(collection.length,16);
 assert.equal(new Set(collection.map(l=>l.catalog_id)).size,collection.length);
 for(const l of collection){
   assert.equal(l.sl.length,3);assert(l.sl.every(s=>s.t&&s.d&&s.e));
   assert(l.question.choices[l.question.correct]);assert(l.question.explanation);
 }
 S.pg='catalog';assert.match(pages(),/Les légumes/);assert.match(pages(),/الفواكه/);
 S.pg='dash';
 assert.doesNotMatch(pages(),/Créer un compte/);assert.equal(adultCodeSettings(),'');
 K=[{id:'123',n:'Lina',h:[]}];L=samples.filter(l=>l.ok);
 S.role='parent';assert.match(pages(),/Lina/);assert.doesNotMatch(pages(),/Imprimer|printOne/);
 S.role='teacher';S.pg='report';assert(pages().includes('Imprimer / PDF'));
 assert(collection.every(alreadyAdded));
 keyOwners=['123'];S.pg='kids';assert.match(pages(),/Révoquer la clé/);
 for(const page of ['dash','kids','report','val','imp','set','planning','inbox']){S.pg=page;draw();assert(pages().length)}
 S.role='kid';S.kid=K[0];S.cur=L[0].id;
 S.pg='set';assert.match(pages(),/Clé activée/);
 keyOwners=[];assert.match(pages(),/Activer ma clé/);
 for(const page of ['home','lib','read','chat','set']){S.pg=page;draw();assert(pages().length)}
 startQuiz();assert.match(pages(),/titre de ce cours/);assert(quiz.choices.length<=3&&quiz.choices.includes(quiz.lesson.ti));
 S.ar=true;assert.equal(tr('fr','ar'),'ar');assert.equal(replyVoice('ary'),'ar-MA');
 assert.equal(commandLanguage('ouvre les fruits'),'fr');S.ar=false;
 assert.equal(commandLanguage('افتح الفواكه'),'ar');
 S.kid.h=['motor','dys','calm','focus'];draw();assert(!autoListen());assert.equal(H().join(','),'dys,calm');assert(!HL.motor&&!HL.focus);
 for(const h of [[],['motor'],['dys'],['blind','deaf']]){S.kid.h=h;assert(!autoListen())}
 for(const h of [['blind'],['audioOnly'],['blind','dys']]){S.kid.h=h;assert(autoVoice());assert(autoListen())}
 S.kid.h=['deaf'];assert(!autoVoice());assert(!autoListen());
 S.kid.h=[];schoolVoice('cours numero deux');assert.equal(S.cur,L[1].id);
 const originalSend=send;
 const question="Est-ce que tu peux m'expliquer la première partie du cours de photosynthèse en arabe ?";
 P.on=false;P.t=0;
 send=(q,v)=>{assert.equal(v,1);assert.equal(chatCommand(q),null);return q};
 for(const q of [question,"Explique la partie du cours numéro un","اشرح لي الجزء الأول من الدرس"]){
   assert.equal(onVoice(q),q);assert.equal(S.cur,L[1].id);assert.equal(S.pg,'read')
 }
 send=originalSend;
 chatCommand('ouvre les fruits');assert.equal(cur().catalog_id,'fr-fruits');
 chatCommand('ouvre les légumes');assert.equal(cur().catalog_id,'fr-legumes');
 chatCommand('افتح الفواكه');assert.equal(cur().catalog_id,'ar-fruits');
 let spokenAnswer=-1;answerQuiz=i=>spokenAnswer=i;
 launchExercise({...L[1],question:{prompt:'Question',choices:['X','Y']}});
 schoolVoice('reponse deux');assert.equal(spokenAnswer,1);
 schoolVoice('الجواب واحد');assert.equal(spokenAnswer,0);
 schoolVoice('الجواب جوج');assert.equal(spokenAnswer,1);
 S.ar=true;draw();assert.equal(document.documentElement.dir,'rtl');
`,context);
console.log('UI smoke test passed');
