import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib';
import type { ITableV2 } from 'aws-cdk-lib/aws-dynamodb';
import { Rule, Schedule } from 'aws-cdk-lib/aws-events';
import { LambdaFunction } from 'aws-cdk-lib/aws-events-targets';
import { Architecture, Function } from 'aws-cdk-lib/aws-lambda';
import { SnsDestination } from 'aws-cdk-lib/aws-lambda-destinations';
import { LogGroup, RetentionDays } from 'aws-cdk-lib/aws-logs';
import { Topic } from 'aws-cdk-lib/aws-sns';
import type { Construct } from 'constructs';
import { PYTHON, pythonCode } from './python-code';

export interface IngestStackProps extends StackProps {
  readonly table: ITableV2;
}

export class IngestStack extends Stack {
  constructor(scope: Construct, id: string, props: IngestStackProps) {
    super(scope, id, props);

    const failures = new Topic(this, 'Failures', { displayName: 'TCG ingest failures' });

    const ingest = new Function(this, 'Ingest', {
      runtime: PYTHON,
      architecture: Architecture.ARM_64,
      handler: 'tcg_ingest.handler.lambda_handler',
      code: pythonCode({
        requirements: 'functions/ingest/requirements.txt',
        include: {
          tcg_ingest: 'functions/ingest/tcg_ingest',
          tcg_shared: 'functions/shared/tcg_shared',
          'tracked_sets.json': 'config/tracked_sets.json',
        },
      }),
      environment: {
        TABLE_NAME: props.table.tableName,
        TRACKED_SETS_PATH: 'tracked_sets.json',
      },
      memorySize: 512,
      timeout: Duration.minutes(5),
      // Lambda retries a failed run twice, then reports it
      retryAttempts: 2,
      onFailure: new SnsDestination(failures),
      logGroup: new LogGroup(this, 'IngestLogs', {
        retention: RetentionDays.ONE_MONTH,
        removalPolicy: RemovalPolicy.DESTROY,
      }),
    });

    props.table.grant(
      ingest,
      'dynamodb:GetItem',
      'dynamodb:BatchGetItem',
      'dynamodb:PutItem',
      'dynamodb:BatchWriteItem',
    );

    new Rule(this, 'Daily', {
      schedule: Schedule.cron({ minute: '0', hour: '21,23' }),
      targets: [new LambdaFunction(ingest)],
    });

    new CfnOutput(this, 'FunctionName', { value: ingest.functionName });
    new CfnOutput(this, 'FailuresTopicArn', { value: failures.topicArn });
  }
}
