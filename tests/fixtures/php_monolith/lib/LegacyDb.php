<?php

namespace Demo;

class LegacyDb
{
    public function connect(): void
    {
        $conn = mysql_connect('localhost', 'user', 'pass');
    }
}
