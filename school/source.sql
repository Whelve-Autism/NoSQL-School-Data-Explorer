PRAGMA foreign_keys = ON;

CREATE TABLE Students (
    StudentID INTEGER PRIMARY KEY,
    FirstName TEXT NOT NULL,
    LastName TEXT NOT NULL,
    Email TEXT NOT NULL,
    PhoneNumber TEXT NOT NULL
);
CREATE TABLE Courses (
    CourseID INTEGER PRIMARY KEY,
    CourseName TEXT NOT NULL,
    Credits INTEGER NOT NULL CHECK (Credits >= 0)
);
CREATE TABLE Enrollments (
    EnrollmentID INTEGER PRIMARY KEY,
    StudentID INTEGER NOT NULL REFERENCES Students(StudentID),
    CourseID INTEGER NOT NULL REFERENCES Courses(CourseID),
    EnrollmentDate TEXT NOT NULL CHECK (
        date(EnrollmentDate, '+0 days') IS NOT NULL
        AND date(EnrollmentDate, '+0 days') = EnrollmentDate
    )
);
CREATE TABLE Grades (
    GradeID INTEGER PRIMARY KEY,
    EnrollmentID INTEGER NOT NULL REFERENCES Enrollments(EnrollmentID),
    Grade TEXT NOT NULL CHECK (Grade GLOB '[A-Z]')
);
