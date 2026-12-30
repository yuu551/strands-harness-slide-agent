const { test } = require('node:test');
const assert = require('node:assert/strict');
const { App, assertions: { Template } } = require('aws-cdk-lib');
const slideAgent = require('./app.cjs');
const synth = context => Template.fromStack(slideAgent(new App({context})));
test('storage only', () => {
  const t = synth({});
  t.resourceCountIs('AWS::BedrockAgentCore::Runtime', 0);
  t.hasResourceProperties('AWS::S3::Bucket', {PublicAccessBlockConfiguration: {
    BlockPublicAcls:true, IgnorePublicAcls:true, BlockPublicPolicy:true, RestrictPublicBuckets:true
  }});
});
for (const sonnet of ['false','true']) test('runtime, sonnet=' + sonnet, () => {
  const t = synth({runtimeKey:'runtime-v1.zip', sonnet});
  t.hasResourceProperties('AWS::BedrockAgentCore::Runtime', {
    AgentRuntimeArtifact:{CodeConfiguration:{Code:{S3:{Prefix:'runtime-v1.zip'}},EntryPoint:['app.py'],Runtime:'PYTHON_3_12'}}
  });
  const p = JSON.stringify(t.findResources('AWS::IAM::Policy'));
  assert.match(p, /us\.anthropic\.claude-haiku-5-5/);
  assert.equal(p.includes('claude-sonnet-5-5'),sonnet==='true');
  assert.match(p,/aws\.codeinterpreter\.v1/);
});
test('invalid key', () => assert.throws(() => synth({runtimeKey:'*'}), /version/));
test('results are private, encrypted and write-once for the runtime', () => {
  const p = synth({runtimeKey:'runtime-v1.zip'}).findResources('AWS::IAM::Policy');
  const statements = Object.values(p).flatMap(x=>x.Properties.PolicyDocument.Statement);
  const puts = statements.filter(s=>s.Action==='s3:PutObject');
  assert.equal(puts.length,1);
  assert.match(JSON.stringify(puts[0].Resource),/results\/\*/);
  assert.deepEqual(puts[0].Condition.StringEquals,{'s3:x-amz-server-side-encryption':'AES256','s3:if-none-match':'*'});
});
for (const enabled of [false,true]) test('AgentCore Web Search enabled=' + enabled, () => {
  const t=synth({runtimeKey:'runtime-v1.zip',webSearch:String(enabled)});
  const policies=Object.values(t.findResources('AWS::IAM::Policy'));
  const searches=policies.flatMap(p=>p.Properties.PolicyDocument.Statement)
    .filter(s=>s.Action==='bedrock-agentcore:InvokeWebSearch');
  assert.equal(searches.length, Number(enabled));
  if (enabled) assert.match(JSON.stringify(searches[0].Resource), /:bedrock-agentcore:us-east-1:aws:tool\/web-search\.v1/);
  t.hasResourceProperties('AWS::BedrockAgentCore::Runtime',{EnvironmentVariables:{WEB_SEARCH:String(enabled)}});
});
