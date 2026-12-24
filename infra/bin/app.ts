import { App, Tags } from 'aws-cdk-lib';
import { ApiStack } from '../lib/api-stack';
import { DataStack } from '../lib/data-stack';
import { IngestStack } from '../lib/ingest-stack';

const app = new App();

const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'us-east-1' };

const data = new DataStack(app, 'TcgData', { env });
new IngestStack(app, 'TcgIngest', { env, table: data.table });
new ApiStack(app, 'TcgApi', { env, table: data.table });

Tags.of(app).add('project', 'tcg-tracker');
