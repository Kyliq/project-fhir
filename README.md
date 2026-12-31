## first steps
first you need to clone the repository and download the data at [Sythea dataset](https://synthetichealth.github.io/synthea-sample-data/downloads/synthea_sample_data_fhir_r4_sep2019.zip).
With docker, open a terminal on the github repository and type `docker compose up -d --build`.
the postgresql database and the python api should be builded
if the container isn't healthy enough, retype the command

## insert the data into the database 
open **etl.py** and launch the code, the first 100 json files of the dataset will be inserted

## open the api
go to [local api](http://localhost:8000/docs) and try the different options 


Type `docker compose down -v` to delete the database from the container.  
