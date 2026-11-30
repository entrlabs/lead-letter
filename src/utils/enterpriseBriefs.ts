import snapshot from '../../public/enterprise-briefs/issues.json';

export const briefs = snapshot.issues;
export type EnterpriseBrief = (typeof briefs)[number];
export const archivePath = '/enterprise-briefs/';
export const briefPath = (brief: EnterpriseBrief) => archivePath + brief.slug + '/';
export const issueLabel = (brief: EnterpriseBrief) => brief.sample ? 'Sample issue' : brief.issue;
export const briefDate = (brief: EnterpriseBrief) => new Intl.DateTimeFormat('en-US', {
  month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC',
}).format(new Date(brief.date));
