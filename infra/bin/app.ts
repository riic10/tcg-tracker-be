import { App, Tags } from 'aws-cdk-lib';
import { DataStack } from '../lib/data-stack';

const app = new App();

const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'us-east-1' };

new DataStack(app, 'TcgData', { env });

Tags.of(app).add('project', 'tcg-tracker');
