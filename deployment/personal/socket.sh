#!/bin/sh
# Only the app role can connect over the private shared socket without peer auth.
sed -i '1i local journal journal trust' "$PGDATA/pg_hba.conf"
