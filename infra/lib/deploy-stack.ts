import { CfnOutput, Duration, Stack, type StackProps } from 'aws-cdk-lib';
import {
  OidcProviderNative,
  OpenIdConnectPrincipal,
  PolicyStatement,
  Role,
} from 'aws-cdk-lib/aws-iam';
import type { IBucket } from 'aws-cdk-lib/aws-s3';
import type { Construct } from 'constructs';

const GITHUB = 'token.actions.githubusercontent.com';

const FRONTEND = 'repo:riic10@171406217/tcg-tracker-fe@1507960399';

export interface DeployStackProps extends StackProps {
  readonly siteFiles: IBucket;
}

export class DeployStack extends Stack {
  constructor(scope: Construct, id: string, props: DeployStackProps) {
    super(scope, id, props);

    const github = new OidcProviderNative(this, 'GitHub', {
      url: `https://${GITHUB}`,
      clientIds: ['sts.amazonaws.com'],
    });

    const frontend = new Role(this, 'FrontendRole', {
      description: 'Lets the frontend repo upload the website from its main branch',
      assumedBy: new OpenIdConnectPrincipal(github, {
        StringEquals: {
          [`${GITHUB}:aud`]: 'sts.amazonaws.com',
          [`${GITHUB}:sub`]: `${FRONTEND}:ref:refs/heads/main`,
        },
      }),
      maxSessionDuration: Duration.hours(1),
    });
    frontend.addToPolicy(
      new PolicyStatement({
        actions: ['s3:ListBucket'],
        resources: [props.siteFiles.bucketArn],
      }),
    );
    frontend.addToPolicy(
      new PolicyStatement({
        actions: ['s3:PutObject'],
        resources: [props.siteFiles.arnForObjects('*')],
      }),
    );

    new CfnOutput(this, 'FrontendRoleArn', { value: frontend.roleArn });
  }
}
