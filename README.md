## first steps
first you need to clone the repository and download the data at 
with docker, open a terminal on the github repository and type `docker compose up -d --build`
the postgresql database and the python api should be builded
if the container isn't healthy enough, retype the command

## insert the data into the database 
open **etl.py** and launch the code, the first 100 json files of the dataset will be inserted

## open the api
go to [local api](http://localhost:8000/docs) and try the different options 
