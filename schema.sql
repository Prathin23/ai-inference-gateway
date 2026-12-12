create extension if not exists vector;
create table if not exists requests(
 trace text primary key,client text not null,created timestamptz default now(),model text,
 input_tokens integer not null,output_tokens integer,ms numeric,micro bigint not null,
 correct boolean,attempts text,status text default 'pending');
create index if not exists daily on requests(client,created);
create table if not exists answers(
 client text not null,scope text not null,embedding vector(384),answer text,model text,
 created timestamptz default now());
create index if not exists scopes on answers(client,scope,created);
create table if not exists trials(
 model text,ok boolean,ms float,correct boolean,created timestamptz default now());
