Acme Render Console
===================

Acme's internal mail-template preview console is exposed through a reverse
proxy. Start as a guest, cross the web trust boundaries, and recover the
per-instance flag from the isolated Linux guest.

The included source_code/ is the white-box local version. To run it:

    docker build -t web_acme_render_console:local source_code
    docker run -d --name acme-local -p 127.0.0.1:18080:8080 web_acme_render_console:local
    docker exec acme-local /usr/local/bin/flag.sh 'TPCTF{local-only-test}'

Open http://127.0.0.1:18080/ after the guest starts. The local test value is
not the answer for the competition instance. Stop the local copy with:

    docker rm -f acme-local
