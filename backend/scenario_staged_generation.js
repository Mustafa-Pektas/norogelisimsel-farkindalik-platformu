'use strict';
const assert=require('node:assert/strict');
const {validateEvents}=require('./scenario_events');
const {createActionDurationDraft}=require('./scenario_action_duration');
const planning=require('./scenario_clip_generation');
const budgetKeys=['actionKind','minDurationS','preferredDurationS','maxDurationS'];
const stateKeys=['subjects','preconditions','effects','audio'];
const clone=x=>JSON.parse(JSON.stringify(x));
const events=v=>[...v.commonEvents,...v.alternatives.flatMap(a=>a.events),...v.closingEvents];
function project(value) {
  const v=clone(value);delete v.continuity;
  for(const e of events(v))e.production=Object.fromEntries(budgetKeys.map(k=>[k,e.production[k]]));
  return v;
}
function budgetGraph(v,request,card) {
  if(!v||v.eventStructureVersion!=='2.0'||v.structure!=='branched'||!Array.isArray(v.alternatives)||!v.alternatives.length)throw Error('Olay/bütçe yapısı eksik.');
  const allowed=['commonStart','structure','commonBehaviorIds','eventStructureVersion','commonEvents','closingEvents','alternatives'];
  const binding=ids=>Array.isArray(ids)&&ids.length&&new Set(ids).size===ids.length&&ids.every(id=>request.behaviors.some(b=>b.behaviorId===id));
  if(Object.keys(v).some(k=>!allowed.includes(k))||!v.commonStart?.trim()||!binding(v.commonBehaviorIds)||
    v.alternatives.some(a=>!a||Object.keys(a).some(k=>!['title','continuation','ending','behaviorIds','events'].includes(k))||
      !['title','continuation','ending'].every(k=>typeof a[k]==='string'&&a[k].trim())||!binding(a.behaviorIds)))throw Error('İlk aşama anlatı/alan/bağları geçersiz.');
  assert.deepEqual(v,project(v),'İlk aşama yalnız olay ve bütçe alanlarını taşımalıdır.');
  const stripped=clone(v);stripped.eventStructureVersion='1.0';
  for(const e of events(stripped))delete e.production;
  const g=validateEvents(stripped,request.behaviors.map(b=>b.behaviorId));
  if(request.behaviors.some(b=>!g.scenes.some(e=>e.behaviorIds.includes(b.behaviorId))))throw Error('Seçilen davranış olaylarda eksik.');
  for(const e of events(v)) {
    if(!e.title?.trim()||!e.description?.trim())throw Error('Somut eylem açıklaması eksik: '+e.id);
    const p=e.production,t=[p.minDurationS,p.preferredDurationS,p.maxDurationS];
    if(!budgetKeys.every(k=>Object.hasOwn(p,k))||!['establish','hold','change','name_call','observe'].includes(p.actionKind)||
      t.some(n=>!Number.isFinite(n)||n<=0||Math.abs(n*1000-Math.round(n*1000))>1e-6)||t[0]>t[1]||t[1]>t[2])throw Error('Eylem süre sınırları geçersiz: '+e.id);
    if((e.eventPhase==='name_call')!==(p.actionKind==='name_call')||(e.eventPhase==='response_observation')!==(p.actionKind==='observe'))throw Error('Evre/tür uyuşmazlığı: '+e.id);
    if(e.eventPhase==='name_call'&&t.some(n=>n!==2))throw Error('Çağrı dilimi 2 sn kalmalı.');
    if(e.eventPhase!=='response_observation'&&t[2]>request.production.maxClipDurationS)throw Error('Atomik olay klip sınırını aşıyor: '+e.id);
    if(p.actionKind==='establish'&&t[2]>4||p.actionKind==='hold'&&t[2]>2)throw Error('Statik olay süre dolduramaz: '+e.id);
    g.scenes.find(s=>s.id===e.id).production=clone(p);
  }
  const paths=planningPaths(g);g.eventStructureVersion='2.0';
  for(const path of paths) {
    let left=false,closing=false;let statics=0;
    for(const id of path) {
      const e=g.scenes.find(e=>e.id===id);
      if(e.eventPhase==='preparation'&&left)throw Error('Hazırlık yalnız başlangıçta olabilir.');
      if(e.eventPhase!=='preparation')left=true;
      if(closing&&e.eventPhase!=='closure')throw Error('Kapanış son ek olmalı.');
      if(e.eventPhase==='closure')closing=true;
      if(['establish','hold'].includes(e.production.actionKind))statics+=e.production.preferredDurationS;
    }
    if(statics>8)throw Error('Statik toplam bütçe aşıldı.');
  }
  const window= request.behaviors.some(b=>b.behaviorId==='D01')?planning.requiredD01ObservationSeconds(card):null;
  const draft=createActionDurationDraft({graph:g,request},paths,{d01WindowS:window,budgetOnly:true});
  return {graph:g,draft};
}
function planningPaths(g){return require('./scenario_events').eventPaths(g);}
function statesSchema(narrative) {
  const properties=narrative.properties.commonEvents.items.properties.production.properties;
  const stateList=(description,effects)=>({type:'array',description,items:{
    type:'object',properties:{
      eventId:{type:'string',description:'Exact ID from the frozen outline.'},
      subjects:{...properties.subjects,minItems:1},
      preconditions:properties.preconditions,
      effects,
      audio:properties.audio,
    },required:['eventId',...stateKeys],
  }});
  return {type:'object',properties:{
    continuity:narrative.properties.continuity,
    changeStates:stateList('Only change events. Each must describe every related visible effect.',{...properties.effects,minItems:1}),
    eventStates:stateList('Only establish, hold, name_call and observe events.',properties.effects),
    issues:{type:'array',description:'Empty on success. If the frozen outline cannot be represented faithfully, report the exact event or shared closure and the missing detail.',items:{type:'string'}},
  },required:['issues']};
}

function materializeStates(value,outline,allowLegacy) {
  const allowed=['continuity','changeStates','eventStates','issues'];
  if(!value||Object.keys(value).some(key=>!allowed.includes(key))||!Array.isArray(value.issues)||
     value.issues.some(issue=>typeof issue!=='string'||!issue.trim()))throw Error('Durum yanıtının alanları geçersiz.');
  if(value.issues.length)throw Error('Taslakta çözülemeyen ayrıntılar: '+value.issues.join(' | '));
  if(!value.continuity||!Array.isArray(value.eventStates))throw Error('Durum kataloğu veya olay etkileri eksik.');
  const enriched=clone(outline);
  const ordered=events(enriched);
  const kinds=new Map(ordered.map(event=>[event.id,event.production.actionKind]));
  const groups=Object.hasOwn(value,'changeStates')&&Array.isArray(value.changeStates)?
    [[value.changeStates,true],[value.eventStates,false]]:
    allowLegacy&&!Object.hasOwn(value,'changeStates')?[[value.eventStates,null]]:null;
  if(!groups)throw Error('Değişim olaylarının durum listesi eksik veya geçersiz.');
  const entries=new Map();
  for(const [group,changesOnly] of groups) {
    for(const entry of group) {
      const id=entry?.eventId;
      if(!entry||Object.keys(entry).length!==stateKeys.length+1||!kinds.has(id)||entries.has(id)||
         stateKeys.some(key=>!Object.hasOwn(entry,key)))throw Error('Geçersiz, tekrarlı veya eksik olay durum kaydı: '+(id??'?'));
      if(changesOnly!==null&&changesOnly!==(kinds.get(id)==='change'))throw Error('Olay durum kaydı yanlış grupta: '+id);
      entries.set(id,entry);
    }
  }
  if(entries.size!==kinds.size)throw Error('Durum kaydı eksik olaylar: '+ordered.filter(event=>!entries.has(event.id)).map(event=>event.id).join(', '));
  enriched.continuity=value.continuity;
  for(const event of ordered) {
    const entry=entries.get(event.id);
    for(const key of stateKeys)event.production[key]=entry[key];
  }
  return enriched;
}
function prepare(stage,request,outline,card) {
  const input=require('./scenario_input_generation');
  if(request.eventStructureVersion!=='2.0'||!request.production)throw Error('Aşamalı üretim süre hedefli 2.0 ister.');
  const schema=clone(input.narrativeSchemaFor(request));
  if(stage==='outline') {
    delete schema.properties.continuity;schema.required=schema.required.filter(k=>k!=='continuity');
    for(const group of [schema.properties.commonEvents,schema.properties.closingEvents,schema.properties.alternatives.items.properties.events]) {
      const p=group.items.properties.production;
      p.properties=Object.fromEntries(budgetKeys.map(k=>[k,p.properties[k]]));p.required=budgetKeys;
      p.properties.actionKind.description='State-free action outline: establish/hold unchanged view; change one concrete motion; name_call only in name_call phase; observe only in response_observation. No effects or state fields in this stage.';
      p.properties.maxDurationS.description='Atomic motion max must fit the requested clip limit. A response movement is a separate short observe event; a separate unchanged observe event can cover the remaining card window. Do not assume response movement lasts 2 seconds.';
      p.description='Only action kind and bounded durations. No state ledger, subjects, preconditions, effects or audio at this stage.';
    }
    return {schema,prompts:{system:`Türkçe alternatifli sentetik senaryonun yalnız olaylarını ve eylem bütçesini üret. Yalnız verilen JSON şeması. Durum defteri/continuity/effects/subjects/audio üretme.
Ortak olaylar commonEvents, alternatifler alternatives[].events, yalnız gerçekten ortak kapanış closingEvents. Kimlikler benzersiz, anlatı ve eylemler somut/uyumlu. Olay/dal sayısı serbest; bekleme, tekrar, ağır çekimle süre doldurma. preparation yalnız kısa başlangıç; closure terminal. preparation değişim içeriyorsa change; establish/hold hareketsizdir. establish≤4, hold≤2 sn; statik tercih toplam≤8 sn; hazırlık≤min(15,hedef/10).
Her olay production {actionKind,minDurationS,preferredDurationS,maxDurationS}: pozitif, en fazla3 ondalık, min≤tercih≤max. Atomik change klip sınırına sığmalı. Statik süre tercihe sabitlenir. Farklı anlamlı oyun/devam ve uygulanabilir kapanış eylemleri HER yolun hedef kapasitesini taşımalı; alternatifleri toplama. Kod kapasite yetersizliğini reddeder.
D01 her yolda tek name_call (actionKind=name_call,min=tercih=max=2); ortak son olay veya her alternatifin ilk olayı. Sonra bitişik response_observation/actionKind=observe. Kart penceresi ${request.behaviors.some(b=>b.behaviorId==='D01')?planning.requiredD01ObservationSeconds(card):'uygulanmaz'} sn toplam. Tepki hareketinin süresini 2 sn'ye sabitleme; çağrı süresi tepki süresi değildir. Tepki ayrı ≤klip sınırı observe olayı, kalan kesintisiz gözlem ayrı observe olabilir. Hangi olayın tepki hareketi, hangisinin değişmeden kalan gözlem olduğunu description içinde açık yaz; sonraki aşama yeni olay icat edemez.
İstenen yaş/isim/nesne/kamera koşullarını koru. Tek ad çağrısı, başka yetişkin yönergesi yok. İçerik/kamera/süre gerçekçiliği insan incelemesi gerektirir.
ÇIKTI ÖNCESİ BÜTÇE ÖZDENETİMİ: Her yolu ayrı hesapla; ortak olayları o yolda bir kez say, alternatifleri birbirine ekleme. Çağrı bittikten sonraki bitişik gözlem olayları toplam kart penceresini (${request.behaviors.some(b=>b.behaviorId==='D01')?planning.requiredD01ObservationSeconds(card):'uygulanmaz'} sn) karşılasın. Yolun min/tercih/max toplamlarını kontrol et: kabul aralığında (${request.production.acceptedDurationRangeS?.min??Math.max(1,request.production.targetDurationS-request.production.maxClipDurationS)}–${request.production.acceptedDurationRangeS?.max??request.production.targetDurationS+request.production.maxClipDurationS} sn) uygulanabilir toplam bulunmalı, tercih ${request.production.targetDurationS} sn olmalı. Eksik bütçeyi statik bekleme/tekrarla değil farklı somut eylemlerle karşıla; süreler fiziksel olarak gerçekçi kalsın. Atomik hareketler ${request.production.maxClipDurationS} sn klip sınırına sığsın; tepki hareketi ve kalan kesintisiz gözlemi gerekiyorsa baştan ayrı olaylar olarak planla. Özdenetim beyanı/ek alan üretme; kod toplamları bağımsız hesaplayıp doğrulayacak.
Ortak kurallar: ${card.commonRules}\nKart: ${card.section}`,user:JSON.stringify(request)}};
  }
  if(stage!=='states')throw Error('Bilinmeyen üretim aşaması.');
  budgetGraph(outline,request,card);
  const d01=request.behaviors.some(behavior=>behavior.behaviorId==='D01');
  const {closingEvents,...narrative}=outline;
  const prompts={system:`Türkçe sentetik video için kabul edilen olaylara yalnız durum ve ses bilgisi ekle. Kimlik, açıklama, sıra, dal ve süreler sabittir.
Çıktı: issues, continuity, changeStates ve eventStates. Başarıda issues=[] ve iki olay listesi bulunur. Kaynaktaki her eventId tam bir kez kullanılmalı. actionKind=change olanlar yalnız changeStates, diğerleri yalnız eventStates içine yazılır. Her kayıt eventId, subjects, preconditions, effects, audio içerir. Kaynak fiziksel olarak temsil edilemiyorsa yalnız issues döndür; olay kimliğini ve somut eksikliği belirt.
1. Önce hareket eden nesneleri olay olay çıkar. Ayrı renkte/biçimde parçalar, aynı türden olup birlikte hareket eden parçalar ve kullanılan kaplar ayrı kimlik taşır. Anlatıda mevcut bir parçanın açık olmayan miktar ve konumunu yalnız eylem ve bütçeyle tutarlıysa somutlaştır. Tek genel blok veya sahne varlığıyla ayrı parçaları örtme. appearance yalnız sabit görünümü tarif eder.
2. Başlangıç defterinde her çocuk/yetişkin için ayrı location, posture, gazeTarget; her nesne için ayrı location ve status kaydı ver. Sonradan kullanılan her orientation, heldBy veya diğer özellik için de ilk değeri açıkça ver. posture yalnız sitting, standing, kneeling, crouching, lying. gazeTarget ve heldBy kayıtlı kimlik veya none.
3. Ortak olayları sırayla yürüt. Başlangıç önceki bağlı klibin bitişidir. effects her görünür değişimi entityId, property, from, to ile taşır; aynı fiziksel duruma aynı kısa değeri ver. Alma/bırakmada parça konumu ve tutan kişi, devrilme/toplamada hareket eden her parçanın konumu, yönelmede değişen baş yönü/bakış ayrı etkiler olabilir. Parçayı sonraki olayda başka kimlikle yazma. Değişen tüm varlıkları subjects listesine koy. Bütün from değerleri olay öncesine uyar; to farklıdır ve her özellik bir kez değişir. preconditions yalnız olayın gerektirdiği değişmeyen durumlar içindir; gerekmiyorsa [] kullan, from değerini tekrar yazma. Bildirilmeyen durumlar değişmez. establish/hold/name_call için effects=[]; observe yalnız gerçek tepkiyi değiştirebilir ve etki varsa tek klibe sığar. Aynı eylem türü, subjects kümesi ve etkileri aynı yolda tekrarlama.
4. Her dalı ortak bölümün bitiş defterinin ayrı kopyasından yürüt. Yalnız bütün giriş değerleri gerçekten eşitse ortak kapanışı kullan. Ayrı kapanış varsa her dalın kendi gelen durumuyla yürüt; diğer daldan nesne konumu veya duruş kopyalama. Çıktıdan önce tüm from değerlerini, nesne hareketlerini ve kapanış girişini tekrar kontrol et.
${d01?`D01: continuity.nameCall kayıtlı yetişkin speakerId, çocuk childId ve ad içerir. name_call olayında yalnız bu adı bir kez doğal sesle söyle, duruş/bakış değiştirme. Sonraki kart gözlemi kesintisiz ${planning.requiredD01ObservationSeconds(card)} sn sürer; tepkiyi yalnız kaynak observe olayına işle. Diğer olaylarda ek yetişkin uyaranı veya ad tekrarı yok. Sessizlik için yalnız {"kind":"silence"} ver.`:''}
Kartın ortak kuralları: ${card.commonRules}\nKart: ${card.section}`,
    user:JSON.stringify({request,acceptedOutline:{...narrative,closingEvents}})};
  return {schema:statesSchema(schema),prompts};
}
function validate(raw,stage,request,outline,card,{allowLegacy=false}={}) {
  const v=JSON.parse(raw);
  if(stage==='outline'){budgetGraph(v,request,card);return v;}
  const value=allowLegacy&&v?.eventStructureVersion==='2.0'?v:materializeStates(v,outline,allowLegacy);
  assert.deepEqual(project(value),outline,'İkinci aşama olay/kimlik/sıra/eylem/bütçeyi değiştirdi.');
  require('./scenario_input_generation').validateNarrative(JSON.stringify(value),request,card);return value;
}
function codePlan(request,value,scenarioId,card) {
  if(!/^generated-[A-Za-z0-9_-]+$/.test(scenarioId))throw Error('Senaryo kimliği geçersiz.');
  const g=validateEvents(value,request.behaviors.map(b=>b.behaviorId),{maxClipDurationS:request.production?.maxClipDurationS,targetDurationS:request.production?.targetDurationS});
  const graph={...g,schemaVersion:'1.2',scenarioId,title:'Aşamalı üretim',language:'tr',behaviorId:request.behaviors[0].behaviorId,cardVersion:request.behaviors[0].cardVersion,behaviors:request.behaviors,ageGroup:request.ageGroup,
    ...(request.production?.clipProfile==='segment_45s'?{clipProfile:'segment_45s'}:{}),
    transitions:g.transitions.map(t=>({...t,description:'Kaynak olay sırası'}))};
  const input=planning.validatePlanRequest({request,graph,planId:scenarioId+'-plan'}),d=planning.durationDraftFor(input,card);
  const plan={schemaVersion:'1.1',planId:input.planId,scenarioId,ageGroup:request.ageGroup,...(request.production?.clipProfile==='segment_45s'?{clipProfile:'segment_45s'}:{}),authoringNote:'Kodla hazırlanmış plan. Kaynak eylem/süre/anlam ve gerçek video sürekliliği insan incelemesi gerektirir.',continuityNotes:d.continuityNotes,visualSuggestions:d.visualSuggestions,
    clips:d.clips.map(c=>({id:c.id,sceneId:c.sceneId,orderInScene:c.orderInScene,targetDurationS:c.targetDurationS,...c.content})),...(d.d01CallTiming?.length?{d01CallTiming:d.d01CallTiming}:{}),durationBudget:d.durationBudget};
  planning.validatePlan(JSON.stringify(plan),input,card);return {graph,plan};
}
module.exports={project,budgetGraph,prepare,validate,codePlan};
