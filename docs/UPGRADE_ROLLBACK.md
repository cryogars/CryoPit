# Upgrade and rollback guide

CryoPit has no database migrations: `cryopit/schema.sql` is the database's
whole shape. A start creates whatever is missing and refuses a database it does
not recognise. Filesystem changes remain recoverable through pending archive and
attachment journals.

## Before upgrading

1. review the release notes for the version you are installing;
2. stop writes or remove the instance from the proxy pool;
3. create and verify a CryoPit backup bundle;
4. record the current application ZIP/image digest and environment file;
5. copy the release candidate to a new application directory;
6. confirm Python 3.11 to 3.14 and install `requirements.lock` in a new virtual environment;
7. run the complete test suite against disposable data.

## Upgrade

Start one instance against a copy of production data first. Confirm
`/readyz`, owner-scoped Home page results, archive/re-archive, attachment
download, and recovery lists. Then schedule the production restart and keep the
previous application directory intact.

## Rollback

Application-only rollback is safe only when the prior release understands the
post-upgrade schema. Otherwise:

1. stop the new application;
2. restore the verified pre-upgrade bundle with `python -m cryopit.ops restore`;
3. restore the previous application build and environment;
4. start it privately and verify health, readiness, pits, and attachments;
5. return it to the proxy pool.

Never point two different CryoPit versions at the same live SQLite database and
export tree simultaneously.
