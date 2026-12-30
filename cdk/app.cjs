const cdk = require('aws-cdk-lib');
const { aws_s3: s3, aws_iam: iam, aws_bedrockagentcore: core } = cdk;

function slideAgent(app) {
  const stack = new cdk.Stack(app, 'StrandsSlideAgent', { env: { region: 'us-east-1' } });
  const bucket = new s3.Bucket(stack, 'Bundles', {
    blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
    encryption: s3.BucketEncryption.S3_MANAGED,
    enforceSSL: true,
    removalPolicy: cdk.RemovalPolicy.DESTROY,
    autoDeleteObjects: true,
  });
  new cdk.CfnOutput(stack, 'BundleBucket', { value: bucket.bucketName });

  const key = app.node.tryGetContext('runtimeKey');
  if (key === undefined) return stack;
  if (!/^runtime-[a-zA-Z0-9_-]+\.zip$/.test(key)) throw Error('Use runtime-<version>.zip');
  const models = ['anthropic.claude-haiku-5-5'];
  if (app.node.tryGetContext('sonnet') === 'true') models.push('anthropic.claude-sonnet-5-5');
  const role = new iam.Role(stack, 'RuntimeRole', {
    assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com', {
      conditions: {
        StringEquals: { 'aws:SourceAccount': stack.account },
        ArnLike: { 'aws:SourceArn': stack.formatArn({ service: 'bedrock-agentcore', resource: 'runtime', resourceName: '*' }) },
      },
    }),
  });
  const policy = new iam.Policy(stack, 'SlideAgentAccess', { statements: [
    new iam.PolicyStatement({
      actions: ['s3:GetObject'],
      resources: [key, 'bundle-kit.zip', 'bundle-skill.zip'].map(k => bucket.arnForObjects(k)),
    }),
    new iam.PolicyStatement({
      actions: ['s3:PutObject'],
      resources: [bucket.arnForObjects('results/*')],
      conditions: { StringEquals: { 's3:x-amz-server-side-encryption': 'AES256', 's3:if-none-match': '*' } },
    }),
    new iam.PolicyStatement({
      actions: ['s3:GetObject'],
      resources: [bucket.arnForObjects('results/*')],
    }),
    // Conversations are overwritten as they grow.
    new iam.PolicyStatement({
      actions: ['s3:GetObject', 's3:PutObject'],
      resources: [bucket.arnForObjects('conversations/*')],
    }),
    new iam.PolicyStatement({
      actions: ['s3:ListBucket'],
      resources: [bucket.bucketArn],
    }),
    new iam.PolicyStatement({
      actions: ['StartCodeInterpreterSession','InvokeCodeInterpreter','StopCodeInterpreterSession'].map(a => 'bedrock-agentcore:' + a),
      resources: [stack.formatArn({ service: 'bedrock-agentcore', account: 'aws', resource: 'code-interpreter', resourceName: 'aws.codeinterpreter.v1' })],
    }),
    new iam.PolicyStatement({
      actions: ['bedrock:InvokeModel'],
      resources: models.flatMap(id => [
        stack.formatArn({ service: 'bedrock', resource: 'inference-profile', resourceName: 'us.' + id }),
        stack.formatArn({ service: 'bedrock', region: 'us-*', account: '', resource: 'foundation-model', resourceName: id }),
      ]),
    }),
  ]});
  const search = app.node.tryGetContext('webSearch') === 'true';
  if (search) policy.addStatements(new iam.PolicyStatement({
    actions: ['bedrock-agentcore:InvokeWebSearch'],
    resources: [stack.formatArn({service: 'bedrock-agentcore', account: 'aws', resource: 'tool', resourceName: 'web-search.v1'})],
  }));
  role.attachInlinePolicy(policy);
  const runtime = new core.CfnRuntime(stack, 'Runtime', {
    agentRuntimeName: 'strands_slide_agent',
    roleArn: role.roleArn,
    networkConfiguration: { networkMode: 'PUBLIC' },
    protocolConfiguration: 'HTTP',
    environmentVariables: { BUCKET: bucket.bucketName, WEB_SEARCH: String(search) },
    agentRuntimeArtifact: { codeConfiguration: {
      code: { s3: { bucket: bucket.bucketName, prefix: key } },
      runtime: 'PYTHON_3_14', entryPoint: ['app.py'],
    }},
  });
  runtime.node.addDependency(policy);
  new cdk.CfnOutput(stack, 'RuntimeArn', { value: runtime.attrAgentRuntimeArn });
  return stack;
}

module.exports = slideAgent;
if (require.main === module) slideAgent(new cdk.App());
