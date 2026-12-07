#!/bin/sh
# Runs once, when the data volume is first created.
# Lets the application user create the throw-away databases used by the migration tests
# (names that start with pharmapredict_). It gets no access to any other database.
mysql -uroot -p"$MYSQL_ROOT_PASSWORD" <<SQL
GRANT ALL PRIVILEGES ON \`pharmapredict\\_%\`.* TO '${MYSQL_USER}'@'%';
SQL
