import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { DataStack } from '../lib/data-stack';

const TABLE = 'AWS::DynamoDB::GlobalTable';

const stack = new DataStack(new App(), 'TestData', {
  env: { account: '123456789012', region: 'us-east-1' },
});
const template = Template.fromStack(stack);

test('creates one table keyed by pk and sk strings', () => {
  template.resourceCountIs(TABLE, 1);
  template.hasResourceProperties(TABLE, {
    KeySchema: [
      { AttributeName: 'pk', KeyType: 'HASH' },
      { AttributeName: 'sk', KeyType: 'RANGE' },
    ],
    AttributeDefinitions: [
      { AttributeName: 'pk', AttributeType: 'S' },
      { AttributeName: 'sk', AttributeType: 'S' },
    ],
  });
});

test('bills per request', () => {
  template.hasResourceProperties(TABLE, { BillingMode: 'PAY_PER_REQUEST' });
});

test('exists only in us-east-1, with deletion protection on and backups off', () => {
  template.hasResourceProperties(TABLE, {
    Replicas: [
      Match.objectLike({
        Region: 'us-east-1',
        DeletionProtectionEnabled: true,
        PointInTimeRecoverySpecification: { PointInTimeRecoveryEnabled: false },
      }),
    ],
  });
});

test('keeps the table when the stack is deleted or the table is replaced', () => {
  template.hasResource(TABLE, { DeletionPolicy: 'Retain', UpdateReplacePolicy: 'Retain' });
});

test('outputs the table name', () => {
  template.hasOutput('TableName', {});
});
