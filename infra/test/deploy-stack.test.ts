import { App, Stack } from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { Bucket } from 'aws-cdk-lib/aws-s3';
import { DeployStack } from '../lib/deploy-stack';

const app = new App();
const env = { account: '123456789012', region: 'us-east-1' };
const siteFiles = Bucket.fromBucketName(new Stack(app, 'TestSite', { env }), 'Files', 'site-files');
const template = Template.fromStack(new DeployStack(app, 'TestDeploy', { env, siteFiles }));

test('accepts sign-ins from GitHub', () => {
  template.hasResourceProperties('AWS::IAM::OIDCProvider', {
    Url: 'https://token.actions.githubusercontent.com',
    ClientIdList: ['sts.amazonaws.com'],
  });
});

test('gives the role only to the main branch of the frontend repo', () => {
  template.resourceCountIs('AWS::IAM::Role', 1);
  const [role] = Object.values(template.findResources('AWS::IAM::Role'));
  expect(role!.Properties.AssumeRolePolicyDocument.Statement).toEqual([
    {
      Action: 'sts:AssumeRoleWithWebIdentity',
      Effect: 'Allow',
      Principal: { Federated: expect.anything() },
      Condition: {
        StringEquals: {
          'token.actions.githubusercontent.com:aud': 'sts.amazonaws.com',
          'token.actions.githubusercontent.com:sub':
            'repo:riic10@171406217/tcg-tracker-fe@1507960399:ref:refs/heads/main',
        },
      },
    },
  ]);
  expect(role!.Properties.MaxSessionDuration).toBe(3600);
});

test('lets the role list and upload website files, and nothing else', () => {
  const [role] = Object.values(template.findResources('AWS::IAM::Role'));
  expect(role!.Properties.ManagedPolicyArns).toBeUndefined();

  const policies = Object.values(template.findResources('AWS::IAM::Policy'));
  const statements = policies.flatMap((p) => p.Properties.PolicyDocument.Statement);
  const bucket = { 'Fn::Join': ['', ['arn:', { Ref: 'AWS::Partition' }, ':s3:::site-files']] };
  const objects = { 'Fn::Join': ['', ['arn:', { Ref: 'AWS::Partition' }, ':s3:::site-files/*']] };
  expect(statements).toEqual([
    { Effect: 'Allow', Action: 's3:ListBucket', Resource: bucket },
    { Effect: 'Allow', Action: 's3:PutObject', Resource: objects },
  ]);
});
