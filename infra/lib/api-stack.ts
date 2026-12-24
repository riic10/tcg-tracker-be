import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib';
import { HttpApi, HttpMethod, HttpStage } from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import type { ITableV2 } from 'aws-cdk-lib/aws-dynamodb';
import { Architecture, Function } from 'aws-cdk-lib/aws-lambda';
import { LogGroup, RetentionDays } from 'aws-cdk-lib/aws-logs';
import type { Construct } from 'constructs';
import { PYTHON, pythonCode } from './python-code';

const PATHS = [
  '/api/games',
  '/api/games/{categoryId}/sets',
  '/api/sets/{groupId}/cards',
  '/api/cards/{productId}',
  '/api/cards/{productId}/history',
];

export interface ApiStackProps extends StackProps {
  readonly table: ITableV2;
}

export class ApiStack extends Stack {
  readonly domain: string;

  constructor(scope: Construct, id: string, props: ApiStackProps) {
    super(scope, id, props);

    const handler = new Function(this, 'Handler', {
      runtime: PYTHON,
      architecture: Architecture.ARM_64,
      handler: 'tcg_api.handler.lambda_handler',
      code: pythonCode({
        include: {
          tcg_api: 'functions/api/tcg_api',
          tcg_shared: 'functions/shared/tcg_shared',
        },
      }),
      environment: { TABLE_NAME: props.table.tableName },
      memorySize: 512,
      timeout: Duration.seconds(10),
      logGroup: new LogGroup(this, 'HandlerLogs', {
        retention: RetentionDays.ONE_MONTH,
        removalPolicy: RemovalPolicy.DESTROY,
      }),
    });

    props.table.grant(handler, 'dynamodb:GetItem', 'dynamodb:Query');

    const api = new HttpApi(this, 'Api', { createDefaultStage: false });
    const integration = new HttpLambdaIntegration('Lambda', handler);
    for (const path of PATHS) {
      api.addRoutes({ path, methods: [HttpMethod.GET], integration });
    }

    const stage = new HttpStage(this, 'Stage', {
      httpApi: api,
      autoDeploy: true,
      throttle: { rateLimit: 10, burstLimit: 20 },
    });

    this.domain = `${api.apiId}.execute-api.${this.region}.${this.urlSuffix}`;
    new CfnOutput(this, 'ApiUrl', { value: stage.url });
  }
}
