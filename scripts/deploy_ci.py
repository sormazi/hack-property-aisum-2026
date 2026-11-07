"""Deploy to existing service; preserve secrets, pin production traffic explicitly."""
import json
import os
import re
import subprocess
import urllib.error
import urllib.request


def run(*args):
    return subprocess.check_output(args, text=True)


def smoke(origin):
    with urllib.request.urlopen(origin + '/', timeout=30) as response:
        if response.status != 200:
            raise RuntimeError('Page smoke check failed')
    try:
        urllib.request.urlopen(origin + '/api/me/looks', timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raise RuntimeError('Authentication smoke check failed') from None
    else:
        raise RuntimeError('Unauthenticated saved-look access must return 401')


def main():
    project = os.environ['GCP_PROJECT']
    region = os.environ['GCP_REGION']
    service = os.environ['GCP_SERVICE']
    number = os.getenv('PR_NUMBER', '')
    if number and not re.fullmatch(r'[1-9][0-9]*', number):
        raise ValueError('Invalid PR number')
    sha = os.environ['DEPLOY_SHA']
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('Invalid deploy SHA')
    base = ['--project', project, '--region', region]
    current = json.loads(run('gcloud', 'run', 'services', 'describe', service,
                             *base, '--format=json'))
    # Cloud Run status URL supplies the service hostname used by traffic tags.
    origin = current['status']['url'].rstrip('/')
    tag = 'pr-' + number if number else 'candidate'
    preview_origin = origin.replace('https://', 'https://' + tag + '---', 1)
    namespace = 'outfit_pr_' + number + '_' if number else 'outfit_'
    revision = service + '-' + sha[:10] + '-' + os.environ.get('GITHUB_RUN_ID', '0') + '-' + os.environ.get('GITHUB_RUN_ATTEMPT', '1')
    # --update-env-vars preserves the current runtime config, secret refs and identity.
    # Both preview and production always override these two fields; never inherit
    # a previous preview namespace or origin into production.
    run('gcloud', 'run', 'deploy', service, *base, '--source', '.', '--quiet',
        '--no-traffic', '--tag', tag, '--revision-suffix', revision[len(service)+1:],
        '--update-env-vars', 'OUTFIT_NAMESPACE=' + namespace + ',APP_ORIGIN=' +
        (preview_origin if number else origin))
    smoke(preview_origin)
    if not number:
        run('gcloud', 'run', 'services', 'update-traffic', service, *base,
            '--to-revisions', revision + '=100', '--quiet')
        smoke(origin)
    url = preview_origin if number else origin
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a') as stream:
            stream.write(f'### Deployment\n\n[Open {"PR preview" if number else "app"}]({url})\n\nCommit: `{sha}`\n')
    print('Deployment URL: ' + url)


if __name__ == '__main__':
    main()
