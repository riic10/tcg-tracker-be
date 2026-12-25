import { App, Tags } from 'aws-cdk-lib';
import { ApiStack } from '../lib/api-stack';
import { DataStack } from '../lib/data-stack';
import { DeployStack } from '../lib/deploy-stack';
import { IngestStack } from '../lib/ingest-stack';
import { SiteStack } from '../lib/site-stack';

const app = new App();

const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'us-east-1' };

const data = new DataStack(app, 'TcgData', { env });
new IngestStack(app, 'TcgIngest', { env, table: data.table });
const api = new ApiStack(app, 'TcgApi', { env, table: data.table });
const site = new SiteStack(app, 'TcgSite', { env, apiDomain: api.domain });
new DeployStack(app, 'TcgDeploy', { env, siteFiles: site.files });

Tags.of(app).add('project', 'tcg-tracker');
