'use strict';
Dyno.load().then((pc) => document.getElementById('form').append(Dyno.form(pc)));
