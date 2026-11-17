#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#else
#include <dlfcn.h>
#endif

static void *sql_lib = 0;

typedef int (*fn_open)(const char*, void**);
typedef int (*fn_close)(void*);
typedef int (*fn_exec)(void*, const char*, void*, void*, char**);
typedef int (*fn_prepare_v2)(void*, const char*, int, void**, const char**);
typedef int (*fn_step)(void*);
typedef const unsigned char* (*fn_column_text)(void*, int);
typedef int (*fn_column_int)(void*, int);
typedef int (*fn_column_count)(void*);
typedef int (*fn_finalize)(void*);
typedef const unsigned char* (*fn_errmsg)(void*);
typedef long long (*fn_last_insert_rowid)(void*);

static fn_open p_open = 0;
static fn_close p_close = 0;
static fn_exec p_exec = 0;
static fn_prepare_v2 p_prepare = 0;
static fn_step p_step = 0;
static fn_column_text p_coltext = 0;
static fn_column_int p_colint = 0;
static fn_column_count p_colcount = 0;
static fn_finalize p_finalize = 0;
static fn_errmsg p_errmsg = 0;
static fn_last_insert_rowid p_lastrowid = 0;

static void load_sqlite(void) {
    if (sql_lib) return;
#ifdef _WIN32
    sql_lib = LoadLibraryA("winsqlite3.dll");
    if (!sql_lib) sql_lib = LoadLibraryA("sqlite3.dll");
#else
    sql_lib = dlopen("libsqlite3.so", RTLD_NOW | RTLD_GLOBAL);
    if (!sql_lib) sql_lib = dlopen("libsqlite3.so.0", RTLD_NOW | RTLD_GLOBAL);
#endif
    if (!sql_lib) return;
#ifdef _WIN32
    p_open = (fn_open)GetProcAddress((HMODULE)sql_lib, "sqlite3_open");
    p_close = (fn_close)GetProcAddress((HMODULE)sql_lib, "sqlite3_close");
    p_exec = (fn_exec)GetProcAddress((HMODULE)sql_lib, "sqlite3_exec");
    p_prepare = (fn_prepare_v2)GetProcAddress((HMODULE)sql_lib, "sqlite3_prepare_v2");
    p_step = (fn_step)GetProcAddress((HMODULE)sql_lib, "sqlite3_step");
    p_coltext = (fn_column_text)GetProcAddress((HMODULE)sql_lib, "sqlite3_column_text");
    p_colint = (fn_column_int)GetProcAddress((HMODULE)sql_lib, "sqlite3_column_int");
    p_colcount = (fn_column_count)GetProcAddress((HMODULE)sql_lib, "sqlite3_column_count");
    p_finalize = (fn_finalize)GetProcAddress((HMODULE)sql_lib, "sqlite3_finalize");
    p_errmsg = (fn_errmsg)GetProcAddress((HMODULE)sql_lib, "sqlite3_errmsg");
    p_lastrowid = (fn_last_insert_rowid)GetProcAddress((HMODULE)sql_lib, "sqlite3_last_insert_rowid");
#else
    p_open = (fn_open)dlsym(sql_lib, "sqlite3_open");
    p_close = (fn_close)dlsym(sql_lib, "sqlite3_close");
    p_exec = (fn_exec)dlsym(sql_lib, "sqlite3_exec");
    p_prepare = (fn_prepare_v2)dlsym(sql_lib, "sqlite3_prepare_v2");
    p_step = (fn_step)dlsym(sql_lib, "sqlite3_step");
    p_coltext = (fn_column_text)dlsym(sql_lib, "sqlite3_column_text");
    p_colint = (fn_column_int)dlsym(sql_lib, "sqlite3_column_int");
    p_colcount = (fn_column_count)dlsym(sql_lib, "sqlite3_column_count");
    p_finalize = (fn_finalize)dlsym(sql_lib, "sqlite3_finalize");
    p_errmsg = (fn_errmsg)dlsym(sql_lib, "sqlite3_errmsg");
    p_lastrowid = (fn_last_insert_rowid)dlsym(sql_lib, "sqlite3_last_insert_rowid");
#endif
}

int mq_sqlite_open(const char *path, void **out_db) {
    load_sqlite();
    if (!p_open) return 1;
    return p_open(path, out_db);
}

int mq_sqlite_close(void *db) {
    if (!p_close) return 1;
    return p_close(db);
}

int mq_sqlite_exec(void *db, const char *sql) {
    if (!p_exec) return 1;
    char *errmsg = 0;
    int rc = p_exec(db, sql, 0, 0, &errmsg);
    if (errmsg) {
        /* ignore free for simplicity; winsqlite frees via sqlite3_free not loaded */
    }
    return rc;
}

int mq_sqlite_prepare(void *db, const char *sql, void **out_stmt) {
    if (!p_prepare) return 1;
    return p_prepare(db, sql, -1, out_stmt, 0);
}

int mq_sqlite_step(void *stmt) {
    if (!p_step) return 1;
    return p_step(stmt);
}

const char *mq_sqlite_column_text(void *stmt, int i) {
    if (!p_coltext) return "";
    const unsigned char *t = p_coltext(stmt, i);
    if (!t) return "";
    return (const char*)t;
}

int mq_sqlite_column_int(void *stmt, int i) {
    if (!p_colint) return 0;
    return p_colint(stmt, i);
}

int mq_sqlite_column_count(void *stmt) {
    if (!p_colcount) return 0;
    return p_colcount(stmt);
}

void mq_sqlite_finalize(void *stmt) {
    if (p_finalize) p_finalize(stmt);
}

const char *mq_sqlite_errmsg(void *db) {
    if (!p_errmsg) return "no sqlite";
    const unsigned char *t = p_errmsg(db);
    if (!t) return "";
    return (const char*)t;
}

long long mq_sqlite_last_insert_rowid(void *db) {
    if (!p_lastrowid) return 0;
    return p_lastrowid(db);
}
