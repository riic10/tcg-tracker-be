import { App, Tags } from 'aws-cdk-lib';
import { DataStack } from '../lib/data-stack';
import { IngestStack } from '../lib/ingest-stack';

const app = new App();

// The account comes from the CLI sign-in, so its ID stays out of the repo.
const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'us-east-1' };

const data = new DataStack(app, 'TcgData', { env });
new IngestStack(app, 'TcgIngest', { env, table: data.table });

Tags.of(app).add('project', 'tcg-tracker');
