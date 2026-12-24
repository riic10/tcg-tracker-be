import { readFileSync } from 'node:fs';
import * as path from 'node:path';
import { runInNewContext } from 'node:vm';
import { App } from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { SiteStack } from '../lib/site-stack';

const env = { account: '123456789012', region: 'us-east-1' };
const stack = new SiteStack(new App(), 'TestSite', { env, apiDomain: 'api.example.com' });
const template = Template.fromStack(stack);

const [distribution] = Object.values(template.findResources('AWS::CloudFront::Distribution'));
const { DefaultCacheBehavior: pages, CacheBehaviors, Origins } =
  distribution!.Properties.DistributionConfig;

test('keeps the bucket private', () => {
  template.hasResourceProperties('AWS::S3::Bucket', {
    PublicAccessBlockConfiguration: {
      BlockPublicAcls: true,
      BlockPublicPolicy: true,
      IgnorePublicAcls: true,
      RestrictPublicBuckets: true,
    },
  });
});

test('lets only this distribution read the bucket', () => {
  const [policy] = Object.values(template.findResources('AWS::S3::BucketPolicy'));
  const allowed = policy!.Properties.PolicyDocument.Statement.filter(
    (statement: { Effect: string }) => statement.Effect === 'Allow',
  );
  expect(allowed).toEqual([
    expect.objectContaining({
      Action: 's3:GetObject',
      Principal: { Service: 'cloudfront.amazonaws.com' },
      Condition: { StringEquals: { 'AWS:SourceArn': expect.anything() } },
    }),
  ]);
});

test('sends only /api requests to the API', () => {
  expect(CacheBehaviors).toHaveLength(1);
  const [api] = CacheBehaviors;
  const origin = Origins.find((o: { Id: string }) => o.Id === api.TargetOriginId);
  expect(api.PathPattern).toBe('/api/*');
  expect(origin.DomainName).toBe('api.example.com');
  expect(origin.CustomOriginConfig.OriginProtocolPolicy).toBe('https-only');
  expect(pages.TargetOriginId).not.toBe(api.TargetOriginId);
});

test('changes page addresses, but never API addresses', () => {
  expect(pages.FunctionAssociations).toHaveLength(1);
  expect(CacheBehaviors[0].FunctionAssociations).toBeUndefined();
});

test('uses HTTPS and security headers everywhere', () => {
  for (const behavior of [pages, ...CacheBehaviors]) {
    expect(behavior.ViewerProtocolPolicy).toBe('redirect-to-https');
    expect(behavior.ResponseHeadersPolicyId).toBeDefined();
  }
});

test('keeps API answers for an hour at most, separately for each range', () => {
  template.hasResourceProperties('AWS::CloudFront::CachePolicy', {
    CachePolicyConfig: Match.objectLike({
      MinTTL: 0,
      DefaultTTL: 0,
      MaxTTL: 3600,
      ParametersInCacheKeyAndForwardedToOrigin: Match.objectLike({
        QueryStringsConfig: { QueryStringBehavior: 'whitelist', QueryStrings: ['range'] },
      }),
    }),
  });
});

test.each([
  ['/', '/index.html'],
  ['/games', '/index.html'],
  ['/games/3/sets/23821', '/index.html'],
  ['/cards/610356/', '/index.html'],
  ['/index.html', '/index.html'],
  ['/assets/index-DpBkhPca.js', '/assets/index-DpBkhPca.js'],
  ['/trading-card.png', '/trading-card.png'],
])('%s is answered with %s', (uri, expected) => {
  const code = readFileSync(path.join(__dirname, '../lib/page-address.js'), 'utf8');
  const result = runInNewContext(`${code}; handler(event)`, { event: { request: { uri } } });
  expect(result.uri).toBe(expected);
});
