// Chaque ligne associe une illustration, un texte à lire et sa description orale.
const collection=[];
function alreadyAdded(item){
  return L.some(l=>l.catalog_id===item.catalog_id||(l.m===item.m&&nz(l.ti)===nz(item.ti)));
}
function lessonCatalog(){
  const remaining=collection.filter(l=>!alreadyAdded(l)).length;
  return `<main class="wrap"><h1>Catalogue de cours</h1>
  <p>Chaque cours contient trois parties illustrées, leurs descriptions et un exercice corrigé. Les cours ajoutés restent en brouillon jusqu’à validation.</p>
  <form id="catalog" onsubmit="importSelection(event)">
    <div class="row"><button type="button" class="gh" onclick="selectLessons(true)">Tout sélectionner (${remaining})</button>
    <button type="button" class="gh" onclick="selectLessons(false)">Désélectionner</button>
    <button type="submit" ${remaining?'':'disabled'}>Ajouter la sélection</button></div>
    ${Object.keys(SUB).map(m=>`<h2>${SUB[m]}</h2><div class="g catalog-grid">${collection.filter(l=>l.m===m).map(l=>{
      const added=alreadyAdded(l);
      return `<article class="c"><label class="row"><input type="checkbox" name="lesson" value="${l.catalog_id}" ${added?'disabled':''}>
        <span aria-hidden="true">${l.em}</span><b class="sp" dir="auto">${esc(l.ti)}</b></label>
        ${added?'<small>Déjà ajouté</small>':''}<p dir="auto">${esc(l.r)}</p>
        <details><summary>Aperçu</summary><div dir="${m==='ar'?'rtl':'ltr'}" lang="${l.l}">
        ${l.sl.map(s=>`<p><span aria-hidden="true">${s.e}</span> ${esc(s.t)}</p>`).join('')}
        <b>${esc(l.question.prompt)}</b><p>${esc(l.question.explanation)}</p></div></details></article>`
    }).join('')}</div>`).join('')}
    <button type="submit" ${remaining?'':'disabled'}>Ajouter la sélection</button>
    <button type="button" class="gh" onclick="go('val')">Mes cours</button>
  </form></main>`
}
function selectLessons(value){
  document.querySelectorAll('#catalog input:not(:disabled)').forEach(el=>el.checked=value)
}
async function importSelection(event){
  event.preventDefault();
  if(S.role!=='teacher')return;
  const form=event.currentTarget,chosen=new Set(new FormData(form).getAll('lesson'));
  const items=collection.filter(l=>chosen.has(l.catalog_id)&&!alreadyAdded(l));
  if(!items.length)return toast('Sélectionne au moins un cours disponible.');
  form.querySelectorAll('[type=submit]').forEach(button=>button.disabled=true);
  const next=Date.now();
  const additions=structuredClone(items).map((l,i)=>({...l,ok:false,id:next+i}));
  L.push(...additions);
  if(!await save()){
    L=L.filter(l=>!additions.includes(l));
    form.querySelectorAll('[type=submit]').forEach(button=>button.disabled=false);
    return;
  }
  if(form.isConnected){
    go('val');
    toast(items.length+' cours ajoutés en brouillon. Vérifie les destinataires avant validation.');
  }
}

function lesson(code,m,ti,em,r,parts,prompt,choices,correct,explanation){
  collection.push({
    catalog_id:code,id:5+collection.length,l:m==='ar'?'ar':'fr',m,ti,em,r,ok:true,
    sl:parts.map(([e,t,d])=>({e,t,d})),
    question:{prompt,choices,correct,explanation}
  });
}

lesson('fr-fruits','fr','Les fruits','🍎',
  'Dans mon panier, je reconnais la pomme, la banane, le raisin et l’orange.',
  [
    ['🍎','La pomme est ronde. Quand je croque dedans, elle fait « crac » !','Une pomme rouge avec une petite feuille verte.'],
    ['🍌🍇','La banane est longue et courbée. Les grains de raisin poussent ensemble en grappes.','Une banane jaune et une grappe de petits grains violets.'],
    ['🍊','Je retire la peau de l’orange. Je sépare ses quartiers. Quel fruit aimerais-tu goûter ?','Une orange ronde à la peau orange.']
  ],
  'Quel fruit pousse en grappes de petits grains ?',['La pomme','Le raisin','La banane'],1,
  'Les petits grains de raisin sont attachés ensemble. Ils forment une grappe.');

lesson('fr-legumes','fr','Les légumes','🥕',
  'Au potager, je découvre la carotte, la pomme de terre, le brocoli et la salade.',
  [
    ['🥕🥔','La partie orange de la carotte pousse dans la terre. La pomme de terre pousse aussi sous la terre.','Une carotte orange, longue et pointue, et une pomme de terre brune et arrondie.'],
    ['🥦','Le brocoli ressemble à un petit arbre. Sa tige porte de petits bouquets verts.','Une tige épaisse avec des bouquets verts tout en haut.'],
    ['🥬','La salade a de grandes feuilles. Dans la cuisine, je lave les feuilles avant de les manger.','Des feuilles vertes réunies autour d’une base claire.']
  ],
  'Quel légume ressemble à un petit arbre ?',['Le brocoli','La pomme de terre','La carotte'],0,
  'Le brocoli a une tige et des bouquets qui font penser aux branches d’un arbre.');

lesson('fr-market','fr','Au marché','🧺',
  'Je prépare une liste, je demande ce que je veux et je remercie le marchand.',
  [
    ['📝🍐🥕','Sur ma liste, il y a une poire et une carotte. Répète les deux mots dans le même ordre.','Une feuille de papier, une poire et une carotte.'],
    ['🧺🍐','Je dis « Bonjour, une poire, s’il vous plaît. » Je mets la poire dans mon panier.','Un panier et une poire verte.'],
    ['🧺🍐🥕','J’ajoute la carotte. J’ai tout ce qui est sur ma liste. Je dis « Merci et au revoir ! »','Le panier est accompagné de la poire et de la carotte.']
  ],
  'La poire est déjà dans mon panier. Que manque-t-il sur ma liste ?',['Une pomme','Une banane','Une carotte'],2,
  'La liste contient une poire et une carotte. Il reste à prendre la carotte.');

lesson('fr-garden','fr','De la graine à la fleur','🌱',
  'Comment une petite graine devient-elle une plante ?',
  [
    ['🫘💧','Je mets une graine de haricot dans la terre. Je l’arrose un peu.','Des graines de haricot près d’une goutte d’eau.'],
    ['🌱','Une racine pousse vers le bas. Une petite tige sort de la terre.','Une jeune pousse verte avec deux feuilles.'],
    ['🌿☀️🌸','Avec de l’eau et de la lumière, la plante grandit. Des fleurs peuvent apparaître.','Des feuilles vertes, un soleil et une fleur rose.']
  ],
  'Quelle partie de la plante pousse dans la terre et absorbe l’eau ?',['La feuille','La racine','La fleur'],1,
  'La racine absorbe l’eau dans la terre. Les feuilles reçoivent la lumière.');

lesson('fr-weather','fr','La météo','🌦️',
  'Je reconnais le soleil, le vent et la pluie grâce à ce que je ressens et ce que j’entends.',
  [
    ['☀️','Le soleil brille. Je sens sa chaleur sur mes bras.','Un disque jaune entouré de rayons.'],
    ['🌬️🍃','Le vent souffle. Les feuilles bougent et font du bruit.','Un souffle d’air et des feuilles emportées par le vent.'],
    ['🌧️☂️','Des gouttes tombent sur mon parapluie. J’entends « ploc, ploc ». Il pleut !','Un nuage laisse tomber des gouttes près d’un parapluie ouvert.']
  ],
  'Qu’est-ce qui fait bouger les feuilles quand il souffle ?',['Le vent','Le soleil','Le parapluie'],0,
  'Le vent est de l’air qui se déplace. Il pousse les feuilles.');

lesson('fr-senses','fr','Les cinq sens','👂',
  'Une pomme peut se découvrir de plusieurs façons. Chaque sens donne un indice différent.',
  [
    ['👃🍎','Avec mon nez, je sens le parfum de la pomme. Avec ma langue, je découvre son goût sucré ou acidulé.','Un nez et une pomme rouge.'],
    ['✋🍎👂','Avec mes doigts, je sens sa peau lisse. Avec mes oreilles, j’entends le bruit de la pomme que l’on croque.','Une main, une pomme et une oreille.'],
    ['👁️🍏','La vue permet de reconnaître sa couleur. Même sans la voir, on peut reconnaître une pomme grâce aux autres indices.','Un œil et une pomme verte.']
  ],
  'Quel sens indique que la peau de la pomme est lisse ?',['L’ouïe','L’odorat','Le toucher'],2,
  'Le toucher permet de sentir si une surface est lisse ou rugueuse.');

lesson('ar-fruits','ar','الفواكه','🍇',
  'في سلّتي تفّاح وموز وعنب وبرتقال. لكلّ فاكهة شكل ومذاق.',
  [
    ['🍎🍌','التفّاحة مستديرة. الموزة طويلة ومنحنية. أقشّر الموزة قبل أكلها.','تفّاحة حمراء بجانب موزة صفراء منحنية.'],
    ['🍇','حبّات العنب صغيرة. تنمو معًا في عنقود. ردّد معي كلمة عنقود.','عنقود فيه حبّات عنب بنفسجية متقاربة.'],
    ['🍊','أقشّر البرتقالة وأقسّمها إلى فصوص. ما الفاكهة التي تحبّها؟','برتقالة مستديرة ذات قشرة برتقالية.']
  ],
  'أيّ فاكهة تنمو حبّاتها في عنقود؟',['البرتقال','الموز','العنب'],2,
  'تجتمع حبّات العنب الصغيرة معًا وتكوّن عنقودًا.');

lesson('ar-veg','ar','الخضروات','🥦',
  'نتعرّف على الجزر والبطاطس والخسّ والبروكلي.',
  [
    ['🥕🥔','ينمو الجزء البرتقالي من الجزرة تحت التراب. وتنمو البطاطس تحت التراب أيضًا.','جزرة برتقالية طويلة وحبّة بطاطس بنّية.'],
    ['🥬','للخسّ أوراق خضراء. أغسل الأوراق قبل أن أضعها في السّلطة.','أوراق خضراء عريضة متقاربة.'],
    ['🥦','يشبه البروكلي شجرة صغيرة. له ساق تتفرّع في أعلاها باقات خضراء.','ساق قصيرة تحمل باقات خضراء صغيرة.']
  ],
  'ما الخضار الذي يشبه شجرة صغيرة؟',['الجزر','البروكلي','البطاطس'],1,
  'ساق البروكلي تشبه جذع الشجرة، والباقات الخضراء تشبه أغصانها.');

lesson('ar-market','ar','في السوق','🧺',
  'أجهّز قائمة المشتريات وأتحدّث مع البائع بأدب.',
  [
    ['📝🍐🥕','أحتاج إلى إجّاصة وجزرة. أكرّر الاسمين لأتذكّرهما.','ورقة وإجّاصة خضراء وجزرة برتقالية.'],
    ['🍐🧺','أقول للبائع «صباح الخير، أريد إجّاصة من فضلك». أضع الإجّاصة في السلّة.','إجّاصة بجانب سلّة.'],
    ['🥕🧺','أطلب جزرة وأضعها في السلّة. أقول للبائع «شكرًا، إلى اللقاء».','جزرة طويلة بجانب السلّة.']
  ],
  'وضعت الإجّاصة في السلّة. ماذا بقي من قائمتي؟',['جزرة','موزة','تفّاحة'],0,
  'كنت أحتاج إلى إجّاصة وجزرة. أخذت الإجّاصة وبقيت الجزرة.');

lesson('ar-garden','ar','من البذرة إلى الزهرة','🌱',
  'نزرع بذرة ونتابع نموّها خطوة خطوة.',
  [
    ['🫘💧','أضع بذرة فاصولياء في التراب وأسقيها بقليل من الماء.','بذور فاصولياء وقطرة ماء.'],
    ['🌱','ينمو الجذر داخل التراب. تخرج ساق صغيرة فوق التراب.','نبتة صغيرة لها ورقتان خضراوان.'],
    ['🌿☀️🌸','تكبر النبتة بمساعدة الماء والضوء. وقد تظهر عليها أزهار.','أوراق خضراء وشمس وزهرة وردية.']
  ],
  'أيّ جزء من النبتة يمتصّ الماء من التربة؟',['الزهرة','الورقة','الجذر'],2,
  'ينمو الجذر داخل التربة ويمتصّ منها الماء.');

lesson('ar-weather','ar','حالة الطقس','☀️',
  'كيف أعرف أنّ الجوّ مشمس أو ممطر أو عاصف؟',
  [
    ['☀️','تشرق الشمس. أشعر بدفئها على يدي.','شمس صفراء تحيط بها أشعّة.'],
    ['🌬️🍃','تهبّ الرياح. تتحرّك أوراق الأشجار وأسمع حفيفها.','هواء يدفع أوراقًا خضراء.'],
    ['🌧️☂️','تتساقط قطرات المطر. أسمع صوتها على المظلّة.','سحابة تتساقط منها قطرات قرب مظلّة مفتوحة.']
  ],
  'ما الذي يحرّك أوراق الشجر عندما يهبّ؟',['الرياح','الشمس','المظلّة'],0,
  'الرياح هواء متحرّك يدفع أوراق الشجر.');

lesson('ar-senses','ar','الحواس الخمس','👂',
  'نتعرّف على التفّاحة باستعمال الحواس.',
  [
    ['👃🍎','أشمّ رائحة التفّاحة بأنفي. أتذوّق طعمها بلساني.','أنف وتفّاحة حمراء.'],
    ['✋🍎👂','ألمس قشرتها الناعمة بأصابعي. أسمع صوت القرمشة بأذني.','يد وتفّاحة وأذن.'],
    ['👁️🍏','نعرف لون التفّاحة بحاسّة البصر. ويمكننا التعرّف عليها باللمس والشمّ أيضًا.','عين وتفّاحة خضراء.']
  ],
  'بأيّ حاسّة أعرف أنّ قشرة التفّاحة ناعمة؟',['السمع','اللمس','الشمّ'],1,
  'نحسّ بنعومة القشرة عندما نلمسها بأصابعنا.');

lesson('math-count','ma','Compter de 1 à 5 avec les fruits','🍓',
  'Je compte une fois chaque fruit. Le dernier nombre donne le total.',
  [
    ['🍐🍐','Je compte deux poires. Une, deux.','Deux poires côte à côte.'],
    ['🍓🍓🍓','Je compte trois fraises. Une, deux, trois.','Trois fraises rouges avec des feuilles vertes.'],
    ['🍐🍐🍓🍓🍓','Je rassemble les poires et les fraises. Un, deux, trois, quatre, cinq.','Deux poires et trois fraises, soit cinq fruits.']
  ],
  'Combien de fruits font deux poires et trois fraises ?',['Quatre','Cinq','Trois'],1,
  'Je pars de deux et je compte trois fruits de plus. Trois, quatre, cinq.');

lesson('math-add','ma','Ajouter des carottes','🥕',
  'Quand j’ajoute des carottes dans un panier, il y en a plus qu’au début.',
  [
    ['🥕🥕','Au début, il y a deux carottes dans mon panier.','Deux carottes orange.'],
    ['🥕🥕➕🥕','J’ajoute une carotte. Après deux vient trois.','Deux carottes, un signe plus et une autre carotte.'],
    ['🥕🥕🥕','Deux plus un font trois. Maintenant, j’ai trois carottes.','Trois carottes réunies.']
  ],
  'J’ai trois carottes et j’en ajoute une. Combien y en a-t-il maintenant ?',['Deux','Trois','Quatre'],2,
  'On avance d’un nombre après trois. On arrive à quatre.');

lesson('math-take','ma','Retirer des pommes','🍏',
  'Quand je retire des pommes de mon panier, il en reste moins.',
  [
    ['🍏🍏🍏🍏','Il y a quatre pommes vertes dans mon panier.','Quatre pommes vertes alignées.'],
    ['🍏🍏🍏','J’en donne une à mon ami. Il reste trois pommes.','Trois pommes vertes.'],
    ['🍏🍏','Je donne encore une pomme. Il reste deux pommes.','Deux pommes vertes.']
  ],
  'Il y a quatre pommes. J’en retire une seule. Combien en reste-t-il ?',['Trois','Une','Quatre'],0,
  'Je recule d’un nombre à partir de quatre. Quatre moins un font trois.');

lesson('math-sort','ma','Comparer deux paniers','🧺',
  'Je compare les quantités avec les mots « plus », « moins » et « autant ».',
  [
    ['🍋🍋','Le premier panier contient deux citrons.','Deux citrons jaunes.'],
    ['🍊🍊🍊','Le deuxième panier contient trois oranges. Trois est plus grand que deux. Il y a plus d’oranges.','Trois oranges rondes.'],
    ['🍋🍋🍋','J’ajoute un citron au premier panier. Il y a maintenant autant de citrons que d’oranges.','Trois citrons jaunes.']
  ],
  'Il y a trois citrons et trois oranges. Que peux-tu dire ?',['Plus de citrons','Autant de chaque fruit','Moins de citrons'],1,
  'Les deux quantités sont égales. Il y a trois fruits dans chaque panier.');
