import 'dart:convert';

Map<String,dynamic>? freezeActionMap(Object? raw) {
  if(raw==null) return null;
  dynamic freeze(Object? value) {
    if(value is Map) return Map<String,dynamic>.unmodifiable(value.map((k,v)=>MapEntry(k as String,freeze(v))));
    if(value is List) return List<dynamic>.unmodifiable(value.map(freeze));
    return value;
  }
  if(raw is! Map) throw const FormatException('Action metadata must be an object.');
  return freeze(raw) as Map<String,dynamic>;
}
Never _fail(String message)=>throw FormatException('Action contract: $message');
bool _text(Object? v)=>v is String&&v.trim().isNotEmpty;
bool _keys(dynamic v,List<String> fields)=>v is Map&&v.keys.every(fields.contains);
String _key(dynamic f)=>'${f['entityId']}.${f['property']}';
bool _same(Map<String,String> a,Map<String,String> b)=>a.length==b.length&&a.entries.every((e)=>b[e.key]==e.value);
class ActionState {
  ActionState(this.before,this.after);
  final Map<String,String> before,after;
}
Map<String,ActionState> validateActionGraph(Map<String,dynamic> graph,List<List<String>> paths,
    {int maxClipDurationS=8,int? targetDurationS}) {
  final c=graph['continuity'];
  if(!_keys(c,['entities','initialState','nameCall'])||c['entities'] is! List||c['entities'].isEmpty) _fail('continuity catalog required.');
  final entities=<String,dynamic>{};
  for(final e in c['entities']) {
    if(!_keys(e,['id','role','appearance'])||!_text(e['id'])||!_text(e['appearance'])||
        !['child','adult','object','environment'].contains(e['role'])||entities.containsKey(e['id'])) { _fail('entity identity/appearance invalid.'); }
    entities[e['id'] as String]=e;
  }
  Map<String,String> facts(dynamic list) {
    if(list is! List||list.isEmpty) _fail('state facts required.');
    final result=<String,String>{};
    for(final f in list) {
      if(!_keys(f,['entityId','property','value'])||!entities.containsKey(f['entityId'])||
          !['location','posture','gazeTarget','status','heldBy','orientation'].contains(f['property'])||!_text(f['value'])||result.containsKey(_key(f))) { _fail('invalid/duplicate state fact.'); }
      if(f['property']=='posture'&&!['sitting','standing','kneeling','crouching','lying'].contains(f['value'])) _fail('unknown posture.');
      if(['gazeTarget','heldBy'].contains(f['property'])&&f['value']!='none'&&!entities.containsKey(f['value'])) _fail('unregistered state target.');
      result[_key(f)]=f['value'] as String;
    }
    return result;
  }
  final initial=facts(c['initialState']);
  final missing=<String>[];
  for(final e in entities.values) {
    final required=['child','adult'].contains(e['role'])?['location','posture','gazeTarget']:e['role']=='object'?['location','status']:<String>[];
    missing.addAll(required.where((p)=>!initial.containsKey('${e['id']}.$p')).map((p)=>'${e['id']}.$p'));
  }
  if(missing.isNotEmpty) _fail('initialState missing required facts: ${missing.join(', ')}. Supply explicit facts; status/appearance/narrative do not replace location, posture or gazeTarget.');
  final call=c['nameCall'];
  if(call!=null&&(!_keys(call,['speakerId','childId','name'])||entities[call['speakerId']]?['role']!='adult'||entities[call['childId']]?['role']!='child'||!_text(call['name']))) _fail('name-call identity invalid.');
  final scenes={for(final s in graph['scenes']) s['id'] as String:s};
  for(final s in scenes.values) {
    final p=s['production'];
    if(!_keys(p,['actionKind','subjects','minDurationS','preferredDurationS','maxDurationS','preconditions','effects','audio'])||
        !['establish','hold','change','name_call','observe'].contains(p['actionKind'])||p['subjects'] is! List||p['subjects'].isEmpty||
        p['subjects'].toSet().length!=p['subjects'].length||p['subjects'].any((id)=>!entities.containsKey(id))) { _fail('atomic action/subjects missing.'); }
    final times=[p['minDurationS'],p['preferredDurationS'],p['maxDurationS']];
    if(times.any((n)=>n is! num||!n.isFinite||n<=0||(n*1000-(n*1000).round()).abs()>1e-6)||times[0]>times[1]||times[1]>times[2]) _fail('ordered duration bounds required.');
    if(p['preconditions'] is! List||p['effects'] is! List||p['effects'].any((e)=>e is! Map)) _fail('preconditions/effects required.');
    final effects=p['effects'] as List;
    if(['establish','hold','name_call'].contains(p['actionKind'])&&effects.isNotEmpty) _fail('static/call action changed state.');
    if(p['actionKind']=='change'&&(effects.isEmpty||effects.map((e)=>e['entityId']).toSet().length!=1)) _fail('split compound/empty changes.');
    if((s['eventPhase']=='name_call')!=(p['actionKind']=='name_call')||(s['eventPhase']=='response_observation')!=(p['actionKind']=='observe')) _fail('action/phase mismatch.');
    if((s['eventPhase']!='response_observation'||effects.isNotEmpty)&&times[2]>maxClipDurationS) _fail('atomic state change exceeds clip limit.');
    if(p['actionKind']=='establish'&&times[2]>4) _fail('establishing shot cannot exceed 4s.');
    if(p['actionKind']=='hold'&&times[2]>2) _fail('static hold cannot fill duration.');
    final audio=p['audio'];
    if(!_keys(audio,['kind','speakerId','text'])||!['silence','speech'].contains(audio['kind'])) _fail('explicit audio required.');
    if(audio['kind']=='silence'&&audio.length!=1) _fail('silence carries hidden speech.');
    if(audio['kind']=='speech'&&(!entities.containsKey(audio['speakerId'])||!_text(audio['text']))) _fail('speech identity invalid.');
    if(s['eventPhase']=='name_call') {
      if(call==null||audio['kind']!='speech'||audio['speakerId']!=call['speakerId']||audio['text']!=call['name']||times.any((n)=>n!=(maxClipDurationS<2?maxClipDurationS:2))) _fail('single fixed name call required.');
    } else if(audio['kind']=='speech'&&entities[audio['speakerId']]['role']=='adult'&&(s['behaviorIds'] as List).contains('D01')) { _fail('unplanned adult speech in D01.'); }
  }
  final states=<String,ActionState>{};
  for(final path in paths) {
    var current=Map<String,String>.from(initial);final seen=<String>{};
    var leftPreparation=false,closing=false,setup=0.0,staticSeconds=0.0;
    for(final id in path) {
      final s=scenes[id],p=s['production'];
      if(s['eventPhase']!='preparation') { leftPreparation=true; }
      else { if(leftPreparation) _fail('preparation must be a short prefix.');setup+=(p['minDurationS'] as num).toDouble(); }
      if(s['eventPhase']=='closure') { closing=true; } else if(closing) { _fail('closure must be terminal.'); }
      if(['establish','hold'].contains(p['actionKind'])) staticSeconds+=(p['preferredDurationS'] as num).toDouble();
      final effects=[for(final e in p['effects']) [e['entityId'],e['property'],e['from'],e['to']]];
      effects.sort((a,b)=>jsonEncode(a).compareTo(jsonEncode(b)));
      final signature=jsonEncode([p['actionKind'],(p['subjects'] as List).toList()..sort(),effects]);
      if(!['name_call','response_observation'].contains(s['eventPhase'])&&!seen.add(signature)) _fail('duplicate action/state transition.');
      if(states[id]!=null&&!_same(current,states[id]!.before)) _fail('branch merge contradicts state.');
      if(p['preconditions'].isNotEmpty) {
        final required=facts(p['preconditions']);
        if(required.entries.any((e)=>current[e.key]!=e.value)) _fail('unearned initial state: $id');
      }
      final before=Map<String,String>.from(current),changed=<String>{};
      for(final e in p['effects']) {
        final key=_key(e);
        if(!_keys(e,['entityId','property','from','to'])||!p['subjects'].contains(e['entityId'])||!_text(e['from'])||!_text(e['to'])||!before.containsKey(key)||e['from']==e['to']||before[key]!=e['from']||!changed.add(key)) _fail('effect lacks prior causal state: $id');
        current[key]=e['to'] as String;
      }
      facts([for(final f in c['initialState']) {...f as Map,'value':current[_key(f)]}]);
      states[id]=ActionState(before,Map<String,String>.from(current));
    }
    if(staticSeconds>8||setup>((targetDurationS??150)/10<15?(targetDurationS??150)/10:15)) _fail('static/setup budget exceeded.');
  }
  return states;
}
String actionCommonText(Map<String,dynamic> graph)=>[
  for(final e in graph['continuity']['entities']) '${e['id']} [${e['role']}]: ${e['appearance']}',
  'Current posture, position and object assembly come ONLY from each clip state; do not impose future states.'
].join('\n');
String _stateText(Map<String,String> state) {final groups=<String,List<String>>{};for(final k in state.keys.toList()..sort()) {final split=k.lastIndexOf('.');final id=k.substring(0,split),property=k.substring(split+1);groups.putIfAbsent(id,()=>[]).add('$property=${state[k]}');}return groups.entries.map((e)=>'${e.key}: ${e.value.join('; ')}').join('\n');}
Map<String,String> actionContent(Map<String,dynamic> graph,dynamic scene,ActionState state) {
  final p=scene['production'],audio=p['audio'],seconds=p['preferredDurationS'] as num;
  final time=seconds==seconds.round()?seconds.round().toString():seconds.toString();
  final active={...p['subjects'] as List,for(final e in graph['continuity']['entities']) if(['child','adult'].contains(e['role'])) e['id']};
  Map<String,String> relevant(Map<String,String> source)=>Map.fromEntries(source.entries.where((e)=>active.contains(e.key.substring(0,e.key.lastIndexOf('.')))));
  return {'plannedAction':scene['description'] as String,'initialState':_stateText(relevant(state.before)),'finalState':_stateText(relevant(state.after)),
    'productionPrompt':"${scene['title']}: ${scene['description']}\nComplete scene state before this action:\n${_stateText(state.before)}\nApply only the declared state transition from Initial state to Final state; all other registered facts stay unchanged.",
    'voiceoverInstructions':audio['kind']=='silence'?'Silence. No speech, narrator, music or added sound effects.':
      '${audio['speakerId']} says exactly ${jsonEncode(audio['text'])} once.${scene['eventPhase']=='name_call'?' The name call ends at $time s in this clip; no second call or instruction.':''}'};
}
void validateActionPlan(Map<String,dynamic> graph,Map<String,dynamic> plan,List<List<String>> paths,{int maxClipDurationS=8,int? targetDurationS}) {
  final ledger=validateActionGraph(graph,paths,maxClipDurationS:maxClipDurationS,targetDurationS:targetDurationS);
  if(plan['continuityNotes']!=actionCommonText(graph)||plan['visualSuggestions']!='Use the registered appearance and each clip state. Do not invent object, posture or position changes.') _fail('shared text contradicts authoritative catalog.');
  for(final s in graph['scenes']) {
    final p=s['production'],clips=(plan['clips'] as List).where((c)=>c['sceneId']==s['id']).toList();
    final duration=clips.fold<double>(0,(n,c)=>n+(c['targetDurationS'] as num).toDouble());
    if(duration<p['minDurationS']-1e-9||duration>p['maxDurationS']+1e-9||
        (['establish','hold'].contains(p['actionKind'])&&(duration-p['preferredDurationS']).abs()>1e-9)) { _fail('action duration bounds exceeded.'); }
    if(p['effects'].isNotEmpty&&clips.length!=1) _fail('state-changing action must be a single clip.');
    final fields=actionContent(graph,s,ledger[s['id']]!);
    for(final c in clips) {
      if(c['extraStimulusStartS']!=null||fields.entries.any((e)=>c[e.key]!=e.value)) _fail('clip changed authoritative action/state/audio.');
    }
  }
  for(final path in paths) {
    final preparationIds=(graph['scenes'] as List).where((s)=>s['eventPhase']=='preparation').map((s)=>s['id']).toSet();
    final seconds=(plan['clips'] as List).where((c)=>path.contains(c['sceneId'])&&preparationIds.contains(c['sceneId']))
      .fold<double>(0,(n,c)=>n+(c['targetDurationS'] as num).toDouble());
    final cap=(targetDurationS??150)/10<15?(targetDurationS??150)/10:15;
    if(seconds>cap+1e-9) _fail('actual preparation exceeds its functional budget.');
  }
}
