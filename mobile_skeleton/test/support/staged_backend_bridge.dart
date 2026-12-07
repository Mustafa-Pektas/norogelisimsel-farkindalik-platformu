import 'dart:convert';
import 'dart:io';

const _handler = r'''
const fs=require('fs'),{EventEmitter}=require('events');
const {createScenarioInputHandler}=require('../backend/scenario_input_generation');
const {project}=require('../backend/scenario_staged_generation');
const data=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));let calls=0;
class Response extends EventEmitter{status(n){this.statusCode=n;return this;}json(b){this.body=b;}}
(async()=>{const r=new Response();await createScenarioInputHandler({modelName:'controlled',generate:async()=>{
calls++;
const v=data.value;
if(data.body.stage==='outline')return JSON.stringify(project(v));
const eventStates=[],changeStates=[];
for(const e of [...v.commonEvents,...v.alternatives.flatMap(a=>a.events),...v.closingEvents]){
  const group=e.production.actionKind==='change'?changeStates:eventStates;
  group.push({
 eventId:e.id,...Object.fromEntries(['subjects','preconditions','effects','audio'].map(key=>[key,e.production[key]])),
 ...(e.description==='Changed without permission'?{description:e.description}:{}),
  });
}
return JSON.stringify({continuity:v.continuity,eventStates,changeStates,issues:[]});
}})({body:data.body},r);process.stdout.write(JSON.stringify({status:r.statusCode||200,body:r.body,calls}));})();
''';

class StagedBridge {
  StagedBridge(this.value);
  final Map<String, dynamic> value;
  int modelCalls = 0;
  final stages = <String>[];
  Future<Map<String, dynamic>> send(Map<String, dynamic> body) async {
    stages.add(body['stage'] as String);
    final dir = Directory.systemTemp.createTempSync('staged-controlled-');
    final file = File('${dir.path}/payload.json')
      ..writeAsStringSync(jsonEncode({'body': body, 'value': value}));
    try {
      final result = Process.runSync(
        'node',
        ['-e', _handler, file.path],
        stdoutEncoding: utf8,
        stderrEncoding: utf8,
      );
      if (result.exitCode != 0) throw StateError(result.stderr as String);
      final reply = jsonDecode(result.stdout as String) as Map<String, dynamic>;
      modelCalls += reply['calls'] as int;
      return {
        ...reply['body'] as Map<String, dynamic>,
        'httpStatus': reply['status'],
      };
    } finally {
      file.deleteSync();
      dir.deleteSync();
    }
  }
}
