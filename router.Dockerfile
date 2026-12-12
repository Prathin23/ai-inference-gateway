FROM eclipse-temurin:21-jdk AS build
WORKDIR /build
COPY Router.java .
RUN javac Router.java
FROM eclipse-temurin:21-jre
COPY --from=build /build/*.class /classes/
USER 10001
CMD ["java","-cp","/classes","Router"]
